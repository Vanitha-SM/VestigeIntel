"""Website Risk Profile, red-flag percentage and website/fraud type recommendation (requirements i, j, k)."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from . import config, db, rules
from .extract import is_hosted, registrable
from .kitdna import similarity as kit_similarity
from .lookalike import brand_match
from .text import classify

FRAUD_TYPES_CONFIRMED = {"benign"}


def build_facts(website: dict, capture: dict | None, analysis: dict | None, intel: dict, reg: dict, look: dict,
                payment_facts: dict, kit: dict | None, cloaking: dict | None, neighbours: dict, history: list[dict],
                complaint_payment_repeats: dict) -> dict:
    s = intel.get("summary") or {}
    f: dict = {}
    domain = website["domain"]
    # ---- domain & infrastructure
    f["domain.age_days"] = s.get("age_days")
    f["domain.privacy_protected"] = s.get("privacy_protected")
    brand = look.get("brand")
    # the platform's own domain says nothing about a page hosted on it
    f["domain.lookalike"] = None if is_hosted(domain) else bool(brand) or bool(look.get("known_variants"))
    f["domain.lookalike_brand"] = brand["brand"] if brand else (look["known_variants"][0]["domain"] if look.get("known_variants") else None)
    f["domain.lookalike_method"] = brand["method"] if brand else (look["known_variants"][0]["method"] if look.get("known_variants") else None)
    bl = reg.get("blacklist") or {}
    f["blacklist.status"] = bl.get("status") if bl.get("status") != "Unknown" else None
    f["blacklist.source"] = bl.get("source") or "—"
    if len(history) >= 2:
        ips = [h.get("ip") for h in history if h.get("ip")]
        f["infra.ip_change_count"] = sum(1 for a, b in zip(ips, ips[1:]) if a != b)
        keys = [(h.get("ip"), tuple(h.get("nameservers") or []), h.get("registrar"), h.get("tls_fingerprint")) for h in history]
        f["infra.change_count"] = sum(1 for a, b in zip(keys, keys[1:]) if a != b)
    else:
        f["infra.ip_change_count"] = None
        f["infra.change_count"] = None
    bad_neighbours = neighbours.get("bad", [])
    f["infra.malicious_ip"] = (len(neighbours.get("bad_ip", [])) > 0) if s.get("ip") else None
    f["infra.suspicious_neighbours"] = len(bad_neighbours) if s.get("ip") or s.get("nameservers") else None
    # ---- TLS
    if s.get("tls_checked"):
        f["tls.checked"] = True
        f["tls.self_signed"] = s.get("tls_self_signed")
        f["tls.hostname_mismatch"] = s.get("tls_hostname_mismatch")
        f["tls.expired"] = s.get("tls_expired")
        f["tls.cert_age_days"] = s.get("tls_cert_age_days")
        f["tls.missing"] = s.get("tls_missing")
        issues = [n for n, k in (("self-signed", "tls_self_signed"), ("hostname mismatch", "tls_hostname_mismatch"),
                                 ("expired", "tls_expired"), ("no certificate", "tls_missing")) if s.get(k)]
        if s.get("tls_cert_age_days") is not None and s["tls_cert_age_days"] < 14:
            issues.append(f"issued {s['tls_cert_age_days']} days ago")
        f["tls.summary"] = ", ".join(issues) or "none"
    else:
        f["tls.checked"] = None
    bad = next((h["certificate"] for h in (db.unj((capture or {}).get("redirect_chain"), []) or []) if h.get("certificate")), None)
    if bad and f.get("tls.summary", "none") == "none":               # met while capturing the page, even with lookups switched off
        f.update({"tls.checked": True, "tls.summary": bad, "tls.self_signed": bad == "self-signed", "tls.expired": bad == "expired",
                  "tls.hostname_mismatch": bad == "for another site", "tls.untrusted": True})
    # ---- content
    if analysis:
        f["page.available"] = True
        cl = analysis.get("claims") or {}
        f["page.misleading_claims"] = cl.get("misleading")
        f["page.unrealistic_offer"] = cl.get("unrealistic")
        f["page.urgent_payment"] = cl.get("urgent") if (cl.get("urgent") and analysis.get("payment_page")) else None
        official = brand is None and registrable(domain) in [o for offs in config.known().get("protected_brands", {}).values() for o in offs]
        known = config.known()
        official = official or registrable(domain) in known.get("official_sites", []) or any(f".{domain}".endswith(f".{s}") for s in known.get("restricted_suffixes", []))
        f["page.official"] = official
        ent = analysis.get("posing_as")
        title_brand = None
        for b, sites in config.known().get("protected_brands", {}).items():
            if domain.split("/")[0] in sites:
                continue
            if re.search(rf"\b{re.escape(b)}\b", (analysis.get("title") or "").lower()):
                title_brand = b
        f["page.impersonated_entity"] = (ent or title_brand) if (ent or title_brand) and not official else None
        f["page.gov_impersonation"] = bool(analysis.get("gov_identity")) and not official
        f["page.bank_impersonation"] = bool(analysis.get("bank_identity")) and not official
        f["page.sensitive_fields"] = ", ".join(analysis.get("sensitive_fields") or []) or None
        c = analysis.get("contacts") or {}
        personal = sorted(set(c.get("phone", [])) | set(c.get("whatsapp", [])) | set(c.get("telegram", [])))
        personal = [p for p in personal if not p.startswith("+911800")]
        f["page.personal_contact"] = ", ".join(personal[:4]) or None
        f["page.credential_form"] = bool(analysis.get("has_password") or "OTP" in (analysis.get("sensitive_fields") or []))
        f["page.brand_mismatch"] = title_brand if title_brand and not official else None
        f["page.high_risk_content"] = any(f.get(k) for k in ("page.misleading_claims", "page.unrealistic_offer", "page.urgent_payment",
                                                              "page.impersonated_entity", "page.credential_form", "page.sensitive_fields"))
    else:
        f["page.available"] = None
    if capture and not capture.get("failure_reason"):
        f["page.redirect_checked"] = True
        chain = db.unj(capture.get("redirect_chain"), []) or []
        start = registrable(urlsplit(capture.get("requested_url") or "").hostname or "")
        final = registrable(urlsplit(capture.get("final_url") or "").hostname or "")
        cross = final and start and final != start and capture.get("mode") != "demo_replica"
        f["page.cross_domain_redirect"] = bool(cross) or bool(analysis and analysis.get("js_redirect"))
        f["page.cloaking"] = bool(cloaking and cloaking.get("detected"))
        parts = []
        if cross:
            parts.append(f"Redirects across domains: {start} → {final} ({len(chain)} hops).")
        if analysis and analysis.get("js_redirect"):
            parts.append(f"Script redirect: {analysis['js_redirect'][:80]}.")
        if cloaking and cloaking.get("detected"):
            parts.append(f"Cloaking: {cloaking.get('reason')}.")
        f["page.redirect_summary"] = " ".join(parts) or "No suspicious redirects."
    else:
        f["page.redirect_checked"] = None
    # ---- kit DNA
    if kit and kit.get("simhash"):
        f["kit.checked"] = True
        matches, verified = [], {}
        for r in db.rows("SELECT c.website_id, c.kit, w.domain FROM captures c JOIN websites w ON w.id=c.website_id "
                         "WHERE c.website_id!=? AND c.kit IS NOT NULL", (website["id"],)):
            other = db.unj(r["kit"], {}) or {}
            if other.get("simhash") and kit_similarity(kit["simhash"], other["simhash"]) >= 0.8 and r["domain"] != domain:
                if _known_fraud(r["website_id"], r["domain"]):
                    matches.append(r["domain"])
                    if kind := _verified_type(r["website_id"]):
                        verified[r["domain"]] = kind
        f["kit.matches_known_fraud"] = ", ".join(sorted(set(matches))[:5]) or None
        f["kit.verified_types"] = verified or None
    else:
        f["kit.checked"] = None
    # ---- intelligence correlation
    f["intel.prior_complaints"] = len(reg.get("complaints") or [])
    flagged = {(x["type"], x["value"]) for x in (db.kv_get("linking", {}) or {}).get("flagged_identifiers", [])}
    f["intel.shared_identifier_flag"] = ("domain", registrable(domain)) in flagged
    f["intel.register_status"] = reg.get("status")
    r_ = reg.get("register") or {}
    f["intel.register_category"] = r_.get("category") or None
    f["intel.prior_action"] = (r_.get("action_detail") or "Previously actioned") if reg.get("status") == "Previously Actioned" else None
    f["intel.related_checked"] = True
    related = [v["domain"] for v in look.get("known_variants", []) if v.get("status") == "Blacklisted"] + neighbours.get("bad_blacklisted", [])
    f["intel.related_blacklisted"] = ", ".join(sorted(set(related))[:5]) or None
    rep = complaint_payment_repeats
    f["intel.repeated_payment_checked"] = True if rep.get("checked") else None
    f["intel.repeated_payment_ids"] = len(rep.get("repeated", []))
    f["intel.repeated_payment_detail"] = "; ".join(f"{x['value']} in {x['count']} other complaint(s)/site(s)" for x in rep.get("repeated", [])[:4])
    f.update(payment_facts)
    return f


def _verified_type(website_id: int) -> str | None:
    """Website type an officer confirmed for this site, if any."""
    rv = db.one("SELECT decision, value FROM reviews WHERE target_type='website' AND target_id=? ORDER BY id DESC LIMIT 1", (str(website_id),))
    return (db.unj(rv["value"], {}) or {}).get("website_type") if rv and rv["decision"] in ("accept", "modify") else None


def _known_fraud(website_id: int, domain: str) -> bool:
    rv = db.one("SELECT decision, value FROM reviews WHERE target_type='website' AND target_id=? ORDER BY id DESC LIMIT 1", (str(website_id),))
    if rv and rv["decision"] in ("accept", "modify"):
        val = db.unj(rv["value"], {}) or {}
        return val.get("website_type") != "benign"
    reg = db.one("SELECT status FROM register WHERE value=? AND kind='domain'", (domain,))
    if reg and reg["status"] in ("Blacklisted", "Previously Actioned"):
        return True
    return bool(db.one("SELECT 1 FROM blacklist WHERE value=? AND status='Confirmed Blacklisted'", (domain,)))


def score(facts: dict, dismissed: set[str] | None = None) -> dict:
    cfg = config.load("scoring")
    res = rules.run_rules(cfg["rules"], facts)
    dismissed = dismissed or set()
    fired = [r for r in res["fired"] if r["id"] not in dismissed]
    dismissed_flags = [r for r in res["fired"] if r["id"] in dismissed]
    passed = res["passed"] + dismissed_flags
    groups, clear = {}, 1.0                                          # clear = what the areas so far leave unexplained
    for g, area in cfg["groups"].items():
        app = [r for r in fired + passed if r["group"] == g]
        tot = sum(r["weight"] for r in app)
        hit = sum(r["weight"] for r in fired if r["group"] == g)
        strength = min(1.0, hit / area["full"])
        clear *= 1 - area["most"] * strength
        groups[g] = {"most": round(100 * area["most"]), "applicable_weight": tot, "fired_weight": hit,
                     "percent": round(100 * strength, 1) if tot else None, "flags": sum(1 for r in fired if r["group"] == g)}
    pct = round(100 * (1 - clear), 1)
    applied_floors = []
    for fl in cfg.get("floors", []):
        if rules.evaluate(fl["when"], facts) and fl["min_percent"] > pct:
            applied_floors.append({"id": fl["id"], "reason": fl["reason"], "min_percent": fl["min_percent"]})
    if applied_floors:
        pct = max(pct, max(f["min_percent"] for f in applied_floors))
    total_app = sum(r["weight"] for r in fired + passed)
    level = rules.level_for(pct, cfg["levels"])
    missing = [k for k in cfg["low_needs"] if facts.get(k) is None]
    if missing and level == next(iter(cfg["levels"])):               # nothing found because the page was never read is not a low risk
        pct, level = None, "Not assessed"
    return {
        "red_flags": len(fired), "applicable_criteria": len(fired) + len(passed),
        "weighted_score": f"{sum(r['weight'] for r in fired):g} / {total_app:g}",
        "percent": pct, "level": level, "page_read": not missing,
        "flag_percent": round(100 * sum(r["weight"] for r in fired) / total_app, 1) if total_app else None,
        "groups": groups, "flags": fired, "dismissed": dismissed_flags, "floors": applied_floors,
        "not_assessed": res["unassessed"],
        "action": (cfg.get("actions") or {}).get(level, "Verify"),
    }


def recommend_type(narrative: str, analysis: dict | None, domain: str, facts: dict, risk: dict, llm_out: dict | None) -> dict:
    """Suggest a website type and fraud type. `considered` records what each input of requirement (k) contributed.
    The answer is the rules'. A local model's answer, when there is one, is added under `model`, and `differs` lists where the two disagree."""
    cats = config.load("categories")
    names = {c["id"]: c["name"] for c in cats["website_types"]}
    considered: list[dict] = []

    def note(source: str, finding: str, effect: str) -> None:
        considered.append({"input": source, "finding": finding, "effect": effect})

    shared = bool(facts.get("intel.shared_identifier_flag"))        # e.g. a classifieds portal named in unrelated complaints
    note("Complaint narrative", "domain is shared by unrelated complaints" if shared else "read" if narrative else "none",
         "not used for the website type" if shared else "keywords counted")
    text = " ".join(["" if shared else narrative or "", (analysis or {}).get("title", ""), (analysis or {}).get("text", "")[:6000], domain.replace("-", " ")])
    wt = classify(text, "website_types")
    for c in cats["website_types"]:
        if any(facts.get(sig) for sig in c.get("signals", [])) and wt["score"] < 2:
            wt = {"id": c["id"], "name": c["name"], "score": 2.0, "matched": [s for s in c.get("signals", []) if facts.get(s)]}
    note("Page text, title and URL", "read" if analysis else "page not captured", f"keywords: {', '.join(wt['matched'])}" if wt["matched"] else "no category keywords")
    if analysis:
        parts = [label for label, on in (("password/OTP form", facts.get("page.credential_form")), ("payment step", analysis.get("payment_page")),
                                         ("registration form", analysis.get("registration_form"))) if on]
        note("Page structure, forms and payment", ", ".join(parts) or "none of note",
             "counts towards phishing" if facts.get("page.credential_form") else "shown in the risk profile")
    earlier = [(d, t) for d, t in (facts.get("kit.verified_types") or {}).items() if t in names and t != "benign"]
    if (cat := facts.get("intel.register_category")) in names and cat != "benign":
        earlier.append((registrable(domain), cat))
    for where, kind in earlier[:1]:                                  # an officer's earlier decision weighs as much as three keywords
        same = kind == wt["id"]
        if same or wt["score"] < 3:
            wt = {"id": kind, "name": names[kind], "score": (wt["score"] if same else 0) + 3, "matched": (wt["matched"] if same else []) + [f"earlier record: {where}"]}
    note("Similar sites and internal records", "; ".join(f"{d}: {names[t]}" for d, t in earlier) or "none on record", "counts towards that type" if earlier else "none")
    ft = classify(narrative + " " + (analysis or {}).get("text", "")[:3000], "fraud_types")
    benign_official = registrable(domain) in [o for offs in config.known().get("protected_brands", {}).values() for o in offs]
    if benign_official or facts.get("intel.register_status") == "Whitelisted or Benign":
        wt = {"id": "benign", "name": "Benign/legitimate website", "score": 3.0, "matched": ["official or whitelisted domain"]}
    elif wt["score"] == 0 and facts.get("domain.lookalike_brand") and "impersonation" in names:
        wt = {"id": "impersonation", "name": names["impersonation"], "score": 1.0, "matched": [f"look-alike of {facts['domain.lookalike_brand']}"]}
    elif wt["score"] == 0 and facts.get("blacklist.status") == "Confirmed Blacklisted" and "other_fraud" in names:
        wt = {"id": "other_fraud", "name": names["other_fraud"], "score": 1.0, "matched": ["on an authorised blacklist"]}
    elif wt["score"] == 0:
        wt = {"id": "undetermined", "name": "Suspicious website – category undetermined", "score": 0.5 if (risk["percent"] or 0) >= 30 else 0.2, "matched": []}
    # these inputs say how suspicious the site is, not what kind it is, so they only support an existing suggestion
    age, support = facts.get("domain.age_days"), 0
    for source, finding, hit in (("Domain age", f"{age} days" if age is not None else "not available", age is not None and age < 90),
                                 ("Look-alike check", str(facts.get("domain.lookalike_brand") or "no match"), bool(facts.get("domain.lookalike"))),
                                 ("Blacklists and threat feeds", str(facts.get("blacklist.status") or "no lists loaded"),
                                  facts.get("blacklist.status") in ("Confirmed Blacklisted", "Reported", "Suspected")),
                                 ("Shared infrastructure", f"{facts.get('infra.suspicious_neighbours') or 0} suspicious neighbour(s)", bool(facts.get("infra.suspicious_neighbours")))):
        support += hit
        note(source, finding, "supports a fraud type" if hit else "no effect")
    conf = min(0.9, 0.35 + 0.12 * wt["score"] + (0.03 * support if wt["id"] not in ("benign", "undetermined") else 0))
    rec = {"source": "rules", "website_type": wt["id"], "website_type_name": wt["name"], "fraud_type": ft["id"], "fraud_type_name": ft["name"],
           "matched": wt.get("matched", []), "fraud_matched": ft.get("matched", []), "confidence": round(conf, 2), "considered": considered}
    if llm_out and llm_out["status"] != "off":                       # beside the rules' answer, never instead of it
        listed = {"website_type": names, "fraud_type": {c["id"]: c["name"] for c in cats["fraud_types"]}}
        rec["model"] = {**llm_out, **{f"{k}_name": n[llm_out[k]] for k, n in listed.items() if llm_out.get(k) in n}}
        rec["differs"] = [k for k in listed if llm_out.get(k) and llm_out[k] != rec[k]]
    return rec
