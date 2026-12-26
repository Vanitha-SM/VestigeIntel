"""Orchestration: complaint -> indicators -> websites -> capture -> assessment -> campaigns."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from pathlib import Path

from . import audit, config, db, domain_intel, kitdna, llm, ownership, page, payments, planner, register, risk
from .extract import Extractor, ground, merge_proposals, page_target
from .capture import FAILURES
from .linking import LINK_TYPES, Item, Linker, Overrides
from .normalize import canonical
from .text import classify, mask

PAYMENT_TYPES = ("upi", "bank_account", "crypto_wallet")


# ------------------------------------------------------------------ extraction
def _named(answer: dict) -> dict:
    names = {t["id"]: t["name"] for t in config.load("categories")["fraud_types"]}
    return {**answer, "fraud_type_name": names[answer["fraud_type"]]} if answer.get("fraud_type") else answer


def confirmed_fraud_type(cid: str) -> dict | None:
    """The fraud type an officer confirmed for this complaint, if any."""
    r = db.one("SELECT username, ts, value FROM reviews WHERE target_type='complaint' AND target_id=? ORDER BY id DESC LIMIT 1", (cid,))
    return {**db.unj(r["value"], {}), "username": r["username"], "ts": r["ts"]} if r else None


def confirm_fraud_type(cid: str, fraud_type: str, username: str) -> dict:
    """Record an officer's fraud type for a complaint. Only this, never the model's suggestion, replaces the rules' type."""
    names = {t["id"]: t["name"] for t in config.load("categories")["fraud_types"]}
    if fraud_type not in names:
        raise ValueError("fraud_type must be one of the types in config/categories.yaml")
    if not db.one("SELECT 1 FROM complaints WHERE complaint_id=?", (cid,)):
        raise LookupError("complaint not found")
    value = {"fraud_type": fraud_type, "fraud_type_name": names[fraud_type], "suggested": db.kv_get(f"types:{cid}")}
    db.run("INSERT INTO reviews(target_type,target_id,username,ts,decision,value,remarks,evidence) VALUES('complaint',?,?,?,'accept',?,'','')",
           (cid, username, db.now(), db.j(value)))
    db.run("UPDATE complaints SET fraud_type=?, fraud_type_name=? WHERE complaint_id=?", (fraud_type, names[fraud_type], cid))
    audit.log(username, "confirm_fraud_type", cid, fraud_type)
    return value


def process_complaint(cid: str, extractor: Extractor | None = None) -> list[int]:
    ex = extractor or Extractor()
    c = db.one("SELECT * FROM complaints WHERE complaint_id=?", (cid,))
    if not c:
        return []
    complainant = db.unj(c["complainant"], {}) or {}
    suspect = db.unj(c["suspect"], {}) or {}
    comp_values = set()
    for field, val in complainant.items():
        for ind in ex.extract(val, source=f"complainant_{field}"):
            comp_values.add(canonical(ind.normalized))
    inds = ex.extract(c["narrative"] or "", "narrative", comp_values)
    for field, val in suspect.items():
        inds += ex.extract_field(val, field, c["narrative"] or "")
    llm_note = None
    proposals = llm.propose_indicators(c["narrative"] or "")
    if proposals is not None:
        accepted, rejected = ground(proposals, c["narrative"] or "")
        added = merge_proposals(inds, accepted)
        inds += added
        llm_note = {"accepted_new": len(added), "rejected": rejected}
    db.run("DELETE FROM indicators WHERE complaint_id=?", (cid,))
    db.many("INSERT INTO indicators(complaint_id,type,value,normalized,role,source,method,start,end,context,verified,note) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cid, i.type, i.value, i.normalized, i.role, i.source, i.method, i.start, i.end, i.context, 1, i.note) for i in inds])
    ownership.reapply(cid)
    ft = classify((c["narrative"] or "") + " " + (c["category_reported"] or ""), "fraud_types")
    db.kv_set(f"types:{cid}", {"rules": {"fraud_type": ft["id"], "fraud_type_name": ft["name"]}, "model": _named(llm.types_for(c["narrative"] or ""))})
    if done := confirmed_fraud_type(cid):                            # the officer's choice outlives reprocessing
        ft = {**ft, "id": done["fraud_type"], "name": done["fraud_type_name"]}
    db.run("UPDATE complaints SET fraud_type=?, fraud_type_name=?, fraud_type_score=?, masked_narrative=? WHERE complaint_id=?",
           (ft["id"], ft["name"], ft["score"], mask(c["narrative"] or ""), cid))
    if llm_note:
        db.kv_set(f"llm_extract:{cid}", llm_note)
    wids = []
    for i in inds:
        target = None if i.role in ("complainant", "reference") else page_target(i, config.known())
        if not target:
            continue
        db.run("INSERT OR IGNORE INTO websites(url,domain,created_at) VALUES(?,?,?)", (*target, db.now()))
        w = db.one("SELECT id FROM websites WHERE url=?", (target[0],))
        db.run("INSERT OR IGNORE INTO website_complaints(website_id,complaint_id) VALUES(?,?)", (w["id"], cid))
        wids.append(w["id"])
    return sorted(set(wids))


# ------------------------------------------------------------------ assessment
def _latest_primary(wid: int) -> dict | None:
    return db.one("SELECT * FROM captures WHERE website_id=? AND profile='desktop' ORDER BY id DESC LIMIT 1", (wid,))


# A block, error or parking page is the host's or a protection service's, so its layout says nothing about who built the site.
NOT_THE_SITE = {FAILURES[k] for k in ("denied", "captcha", "geo", "unavailable", "suspended", "expired")}


def _readable(cap: dict | None) -> bool:
    """Did this capture reach the site's own page? A block, error or parking page is somebody else's."""
    return bool(cap) and cap.get("failure_reason") not in NOT_THE_SITE and _analysis_from_capture(cap) is not None


def _last_readable(wid: int) -> dict | None:
    rows = db.rows("SELECT * FROM captures WHERE website_id=? AND profile='desktop' AND html_path IS NOT NULL ORDER BY id DESC", (wid,))
    return next((c for c in rows if _readable(c)), None)


def _analysis_from_capture(cap: dict | None) -> dict | None:
    p = config.abs_data(cap.get("html_path")) if cap else None
    if not p or not p.exists():
        return None
    if cap.get("failure_reason") and cap["failure_reason"] in ("DNS resolution failure", "Timeout"):
        return None
    return page.analyze(p.read_text(encoding="utf-8", errors="replace"), cap.get("final_url") or "")


def _neighbours(domain: str) -> dict:
    lk = Linker()
    n = domain_intel.infra_neighbours(domain)
    me = (domain_intel.lookup(domain).get("summary") or {})
    bad, bad_ip, bad_bl = set(), set(), set()

    def is_bad(d: str) -> tuple[bool, bool]:
        st = register.domain_status(d)
        bl = st["status"] in ("Blacklisted", "Previously Actioned")
        a = db.one("SELECT a.risk FROM assessments a JOIN websites w ON w.id=a.website_id WHERE w.domain=? AND a.current=1 LIMIT 1", (d,))
        lvl = (db.unj(a["risk"], {}) or {}).get("level") if a else None
        return bl or lvl in ("High", "Critical") or st["status"] in ("Under Monitoring", "Previously Reported"), bl

    ip_ok = me.get("ip") and lk.weight("ip", me["ip"])[0] >= 0.1
    ns_ok = me.get("nameservers") and lk.weight("nameserver_set", "|".join(sorted(me["nameservers"])))[0] >= 0.1
    for kind in ("ip", "nameservers", "certificate", "registrant"):     # past addresses are shown but prove little
        ds = n[kind]
        if (kind == "ip" and not ip_ok) or (kind == "nameservers" and not ns_ok):
            continue
        for d in ds:
            b, bl = is_bad(d)
            if b:
                bad.add(d)
                if kind == "ip" and bl:
                    bad_ip.add(d)
            if bl:
                bad_bl.add(d)
    return {"bad": sorted(bad), "bad_ip": sorted(bad_ip), "bad_blacklisted": sorted(bad_bl), "all": n, "common_infra_ignored": not ip_ok}


def infrastructure_clusters() -> list[dict]:
    """Groups of domains joined by a shared address, name servers, certificate or registrant (requirement m).
    Common hosting (CDNs, big registrars) is ignored, as it is in linking."""
    lk = Linker()
    holders: dict[tuple[str, str], set[str]] = {}
    for r in db.rows("SELECT domain, data FROM domain_intel"):
        s = (db.unj(r["data"], {}) or {}).get("summary") or {}
        for kind, evidence, value in (("IP address", "ip", s.get("ip")), ("name servers", "nameserver_set", "|".join(sorted(s.get("nameservers") or []))),
                                      ("certificate", "cert_fingerprint", s.get("tls_fingerprint")), ("registrant", None, s.get("registrant"))):
            if value and (evidence is None or lk.weight(evidence, value)[0] >= 0.1):
                holders.setdefault((kind, value), set()).add(r["domain"])
    shared = {k: v for k, v in holders.items() if len(v) > 1}
    clusters: list[set[str]] = []
    for ds in shared.values():
        joined = set(ds).union(*(c for c in clusters if c & ds))
        clusters = [c for c in clusters if not c & ds] + [joined]
    return [{"domains": sorted(c), "shared": [{"kind": k, "value": v.replace("|", ", "), "domains": sorted(ds)} for (k, v), ds in shared.items() if ds <= c]}
            for c in sorted(clusters, key=lambda c: (-len(c), min(c)))]


def _payment_repeats(wid: int, site_ids: list[str], include_complaint_ids: bool = True) -> dict:
    linked = [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM website_complaints WHERE website_id=?", (wid,))]
    comp_ids = {r["normalized"] for r in db.rows(
        f"SELECT normalized FROM indicators WHERE complaint_id IN ({','.join('?' * len(linked)) or 'NULL'}) "
        f"AND type IN ('upi','bank_account','crypto_wallet') AND role!='complainant'", linked)} if include_complaint_ids else set()
    values = sorted(set(site_ids) | comp_ids)
    out = []
    for v in values:
        others = [c for c in register.repeated("upi", v) + register.repeated("bank_account", v) + register.repeated("crypto_wallet", v) if c not in linked]
        sites = [r["website_id"] for r in db.rows("SELECT website_id, payment FROM captures WHERE website_id!=? AND payment LIKE ?", (wid, f"%{v}%"))]
        n = len(set(others)) + len(set(sites))
        if n:
            out.append({"value": v, "count": n, "complaints": sorted(set(others))[:10], "websites": sorted(set(sites))[:10]})
    return {"checked": bool(values), "repeated": out}


def _model_types(complaint_ids: list[str], analysis: dict | None, facts: dict) -> dict:
    """The model was measured on one complaint and one page, so it is asked about one: the first complaint naming the site."""
    if not llm.types_settings().get("enabled"):
        return {"status": "off"}
    if facts.get("intel.shared_identifier_flag"):
        return {"status": "skipped", "reason": "unrelated complaints name this site"}
    cid = complaint_ids[0] if complaint_ids else None
    text = (db.one("SELECT narrative FROM complaints WHERE complaint_id=?", (cid,)) or {}).get("narrative") or "" if cid else ""
    page_ = (analysis.get("title", ""), analysis.get("text", "")) if analysis else (None, None)
    return {**llm.types_for(text, *page_), "complaint_id": cid}


def assess(wid: int, username: str = "system", plan: dict | None = None) -> dict:
    w = db.one("SELECT * FROM websites WHERE id=?", (wid,))
    latest = cap = _latest_primary(wid)
    read_now = (plan["analysis"] is not None and (cap or {}).get("failure_reason") not in NOT_THE_SITE) if plan else _readable(cap)
    if not read_now:                                                 # blocked, offline or parked now: judge the last copy of the real page, if any
        cap = _last_readable(wid)
    fresh = plan if read_now else None
    analysis = fresh["analysis"] if fresh else _analysis_from_capture(cap)
    if cap and fresh is None:
        followups = db.unj(cap.get("followups"), []) or []
        qr = (db.unj(cap.get("payment"), {}) or {}).get("qr", [])
        kit = db.unj(cap.get("kit"), None)
    else:
        followups, qr, kit = (fresh or {}).get("followups", []), (fresh or {}).get("qr", []), (fresh or {}).get("kit")
    cloaking = fresh.get("cloaking") if fresh else (db.kv_get(f"cloaking:{wid}") or None)
    if fresh is not None:
        db.kv_set(f"cloaking:{wid}", cloaking)
    complaints = [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM website_complaints WHERE website_id=?", (wid,))]
    narrative = " ".join((db.one("SELECT narrative FROM complaints WHERE complaint_id=?", (c,)) or {}).get("narrative", "") for c in complaints[:5])
    intel = domain_intel.lookup(w["domain"])
    reg = register.domain_status(w["domain"])
    look = register.lookalikes(w["domain"])
    hist_caps = db.rows("SELECT payment FROM captures WHERE website_id=? AND profile='desktop' ORDER BY id", (wid,))
    history_ids = [set((db.unj(h["payment"], {}) or {}).get("page_identifiers", [])) for h in hist_caps]
    pay = payments.analyse(analysis, w["domain"], qr, followups, history_ids,
                           (analysis or {}).get("posing_as") or (analysis or {}).get("title"))
    decisions = flag_decisions(wid)
    dismissed = {flag for flag, decision in decisions.items() if decision == "dismiss"}
    pscore = payments.score(pay["facts"], dismissed)
    neighbours = _neighbours(w["domain"])
    # payments named in complaints are not attributable to a domain the linker flagged as shared/decoy
    shared = ("domain", w["domain"]) in {(x["type"], x["value"]) for x in (db.kv_get("linking", {}) or {}).get("flagged_identifiers", [])}
    repeats = _payment_repeats(wid, pay.get("identifiers", []), include_complaint_ids=not shared)
    facts = risk.build_facts(w, cap, analysis, intel, reg, look, pay["facts"], kit, cloaking, neighbours,
                             domain_intel.history(w["domain"]), repeats)
    rsk = risk.score(facts, dismissed)
    if latest and (not cap or cap["id"] != latest["id"]):
        rsk["last_check"] = {"ts": latest["ts"], "problem": latest.get("failure_reason") or "no page was saved", "copy_from": cap["ts"] if cap else None}
    llm_out = _model_types(sorted(complaints), analysis, facts)
    cls = risk.recommend_type(narrative, analysis, w["domain"], facts, rsk, llm_out)
    db.run("UPDATE assessments SET current=0 WHERE website_id=?", (wid,))
    aid = db.run("INSERT INTO assessments(website_id,ts,facts,risk,payment,classification,llm,current) VALUES(?,?,?,?,?,?,?,1)",
                 (wid, db.now(), db.j(facts), db.j(rsk), db.j({"table": pay["table"], "score": pscore, "facts": pay["facts"]}),
                  db.j({**cls, "register_status": reg["status"], "blacklist": reg["blacklist"], "lookalike": look,
                        "neighbours": neighbours, "repeats": repeats}), db.j(llm_out)))
    audit.log(username, "assess", w["url"], f"assessment={aid} level={rsk['level']} pct={rsk['percent']}")
    return {"assessment_id": aid, "risk": rsk, "payment": pscore, "classification": cls}


def flag_decisions(wid: int) -> dict[str, str]:
    """Latest officer decision per red flag: flag id -> confirm | dismiss."""
    return {r["target_id"].split(":", 1)[1]: r["decision"] for r in _latest_flag_reviews(wid)}


def confirmed_reasons(wid: int) -> dict[str, str]:
    """What each confirmed red flag said when the officer confirmed it: flag id -> reason."""
    return {r["target_id"].split(":", 1)[1]: (db.unj(r["value"], {}) or {}).get("reason") or ""
            for r in _latest_flag_reviews(wid) if r["decision"] == "confirm"}


def _latest_flag_reviews(wid: int) -> list[dict]:
    rows = db.rows("SELECT * FROM reviews WHERE target_type='flag' AND target_id LIKE ? ORDER BY id", (f"{wid}:%",))
    latest = {}
    for r in rows:
        latest[r["target_id"]] = r
    return list(latest.values())


def analyse_website(wid: int, username: str = "system") -> dict:
    w = db.one("SELECT * FROM websites WHERE id=?", (wid,))
    plan = planner.run(w, username)
    res = assess(wid, username, plan)
    res["planner_seconds"] = plan["seconds"]
    return res


# ------------------------------------------------------------------ linking


def linking_items() -> tuple[list[Item], dict]:
    items = []
    intel = {r["domain"]: (db.unj(r["data"], {}) or {}).get("summary") or {} for r in db.rows("SELECT domain, data FROM domain_intel")}
    kits: dict[str, set[str]] = {}                                   # every page captured on a domain counts, not only the last one
    for r in db.rows("SELECT w.domain, c.kit, c.failure_reason FROM captures c JOIN websites w ON w.id=c.website_id WHERE c.profile='desktop' AND c.kit IS NOT NULL"):
        if r["failure_reason"] in NOT_THE_SITE:
            continue
        k = db.unj(r["kit"], {}) or {}
        if k.get("simhash"):
            kits.setdefault(r["domain"], set()).add(k["simhash"])
    ip_count: dict[str, int] = {}
    for s in intel.values():
        if s.get("ip"):
            ip_count[s["ip"]] = ip_count.get(s["ip"], 0) + 1
    inds = db.rows("SELECT complaint_id, type, normalized FROM indicators WHERE verified=1 AND role NOT IN ('complainant','reference')")
    by_c: dict[str, list] = {}
    for i in ownership.usable(inds):
        if i["type"] not in LINK_TYPES:
            continue
        t = "phone" if i["type"] == "whatsapp" else i["type"]
        lst = by_c.setdefault(i["complaint_id"], [])
        lst.append((t, i["normalized"]))
        if t == "domain":
            d = i["normalized"]
            s = intel.get(d) or {}
            if s.get("ip"):
                lst.append(("ip", s["ip"], d))
            if s.get("nameservers"):
                lst.append(("nameserver_set", "|".join(sorted(s["nameservers"])), d))
            if s.get("tls_fingerprint"):
                lst.append(("cert_fingerprint", s["tls_fingerprint"], d))
            lst += [("kit", k, d) for k in kits.get(d, ())]
    for c in db.rows("SELECT complaint_id, narrative, fraud_type FROM complaints"):
        items.append(Item(c["complaint_id"], c["narrative"] or "", c["fraud_type"] or "other", sorted(set(by_c.get(c["complaint_id"], [])))))
    return items, ip_count


def overrides() -> Overrides:
    ov = Overrides()
    for r in db.rows("SELECT * FROM link_overrides"):
        a, b = r["pair"].split("|")
        (ov.removed_pairs if r["action"] == "remove" else ov.confirmed_pairs).add((a, b))
    for r in db.rows("SELECT * FROM identifier_overrides"):
        {"decoy": ov.decoy_identifiers, "shared": ov.shared_identifiers, "genuine": ov.genuine_identifiers}[r["action"]].add(r["key"])
    return ov


def recompute_campaigns(username: str = "system") -> dict:
    t0 = time.perf_counter()
    items, ip_count = linking_items()
    known = dict(config.known())
    whitelisted = [r["value"] for r in db.rows("SELECT value FROM register WHERE kind='domain' AND status='Whitelisted or Benign'")]
    known["platform_domains"] = list(known.get("platform_domains", [])) + whitelisted
    out = Linker(known=known).run(items, overrides(), ip_count, with_questions=True)
    out["computed_at"] = db.now()
    out["seconds"] = round(time.perf_counter() - t0, 3)
    db.kv_set("linking", out)
    audit.log(username, "recompute_campaigns", "", db.j(out["stats"]))
    return out


# ------------------------------------------------------------------ jobs
_jobs: dict[str, dict] = {}
_job_lock = threading.Lock()


def start_job(name: str, fn, *args) -> str:
    jid = uuid.uuid4().hex[:10]
    _jobs[jid] = {"id": jid, "name": name, "status": "running", "progress": "", "started": db.now(), "result": None}

    def runner():
        with _job_lock:  # one heavy job at a time keeps SQLite and the browser predictable
            try:
                _jobs[jid]["result"] = fn(jid, *args)
                _jobs[jid]["status"] = "done"
            except Exception as e:  # noqa: BLE001
                _jobs[jid]["status"] = "failed"
                _jobs[jid]["error"] = f"{e}\n{traceback.format_exc()[-1500:]}"
            _jobs[jid]["finished"] = db.now()

    threading.Thread(target=runner, daemon=True).start()
    return jid


def job(jid: str) -> dict | None:
    return _jobs.get(jid)


def progress(jid: str | None, msg: str) -> None:
    if jid and jid in _jobs:
        _jobs[jid]["progress"] = msg


def full_run(jid: str | None, complaint_ids: list[str], username: str) -> dict:
    ex = Extractor()
    wids = set()
    for n, cid in enumerate(complaint_ids, 1):
        wids.update(process_complaint(cid, ex))
        if n % 20 == 0:
            progress(jid, f"extracted {n}/{len(complaint_ids)} complaints")
    times = []
    wl = sorted(wids)
    for n, wid in enumerate(wl, 1):
        progress(jid, f"capturing website {n}/{len(wl)}")
        has = db.one("SELECT 1 FROM captures WHERE website_id=? LIMIT 1", (wid,))
        if has:
            assess(wid, username)
        else:
            t0 = time.perf_counter()
            analyse_website(wid, username)
            times.append(time.perf_counter() - t0)
    # earlier assessments may change once all sites are known (kit families, shared payment IDs, decoy flags)
    progress(jid, "linking complaints into campaigns")
    recompute_campaigns(username)
    progress(jid, "re-assessing with full intelligence picture")
    for wid in wl:
        assess(wid, username)
    link = recompute_campaigns(username)
    res = {"complaints": len(complaint_ids), "websites": len(wl), "campaigns": link["stats"]["campaigns"],
           "seconds_per_website": round(sum(times) / len(times), 2) if times else None}
    db.kv_set("last_run", res)
    return res


def reassess_all(jid: str | None, username: str) -> dict:
    ws = [r["id"] for r in db.rows("SELECT id FROM websites")]
    for n, wid in enumerate(ws, 1):
        progress(jid, f"re-assessing {n}/{len(ws)}")
        assess(wid, username)
    recompute_campaigns(username)
    return {"websites": len(ws)}
