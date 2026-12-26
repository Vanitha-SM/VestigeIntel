"""Bounded capture planner.

Fixed: every URL gets one read-only primary capture (desktop profile).
Decided: the planner then chooses follow-up checks from what it observed, within the caps in
settings.yaml (planner.*), and logs every decision WITH its reason, including skipped steps:
  * second browser profile (mobile)  - when there are cloaking signals
  * same-site payment/registration pages - when the page points to them
  * QR decoding                      - when QR/payment images are present
  * RDAP / DNS / TLS / ASN lookups   - unless the domain is whitelisted/official
  * related-domain notes             - domains reached through redirects or page references
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import audit, capture, config, db, domain_intel, kitdna, page
from .extract import is_hosted, on_shared_host, registrable
from .text import Corpus

PAY_LINK = re.compile(r"pay|deposit|recharge|checkout|invest|register|apply|signup|sign-up|withdraw|wallet|kyc|verify", re.I)


def _store(website_id: int, capture_id: int, kind: str, name: str, data: bytes) -> tuple[str, str]:
    d = config.data_dir() / "evidence" / str(website_id)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{capture_id}_{name}"
    path.write_bytes(data)
    digest = audit.register_evidence(kind, str(path), website_id, capture_id)
    return config.rel_data(path), digest


def _one_capture(url: str, profile: str) -> dict:
    fetch_url, mode, fail = capture.resolve_target(url)
    if fail:
        return {"mode": mode, "fetch_url": None, "failure": fail, "chain": [], "final_url": url, "status": None, "body": b""}
    r = capture.http_fetch(fetch_url, mode, profile)
    r["mode"], r["fetch_url"] = mode, fetch_url
    html = r["body"].decode("utf-8", "replace") if r.get("body") else ""
    if not r["failure"]:
        b = capture.browser_capture(r["final_url"] or fetch_url, mode, profile, any(h.get("certificate") for h in r["chain"]))
        r["browser"] = b
        if not b.get("error"):
            html = b.get("html") or html
            if b.get("final_url") and b["final_url"] != r["final_url"]:
                r["chain"].append({"url": b["final_url"], "status": b.get("status"), "client_side": True})
                r["final_url"] = b["final_url"]
        host = registrable(urlsplit(r["final_url"] or fetch_url).hostname or "")
        key = capture.classify_body(r["status"], html, platform=host in config.known().get("platform_domains", []))
        r["failure"] = key
    r["html"] = html
    return r


def _display_url(original: str, r: dict) -> str:
    """For demo replicas, express the final URL in the suspect's own domain (so redirects read naturally)."""
    if r.get("mode") != "demo_replica" or not r.get("final_url"):
        return r.get("final_url") or original
    demo = config.settings()["demo_hosts"]
    base, mapping, fu = demo["base_url"].rstrip("/"), demo["map"], r["final_url"]
    if not fu.startswith(base):
        return fu
    rest = fu[len(base):]
    host = (urlsplit(original if "://" in original else "http://" + original).hostname or "").lower()
    for d in [host, registrable(host)] + sorted(mapping, key=lambda k: -len(mapping[k])):
        p = mapping.get(d)
        if p and (rest == p or rest.startswith(p + "/") or rest.startswith(p + "?")):
            return f"https://{d}{rest[len(p):]}"
    return fu


def run(website: dict, username: str = "system") -> dict:
    s = config.settings()["planner"]
    url, wid = website["url"], website["id"]
    log, followups, t0 = [], [], time.perf_counter()

    def note(step: str, decision: str, reason: str, result: str = "") -> None:
        log.append({"step": step, "decision": decision, "reason": reason, "result": result})

    # ---- primary capture (always)
    r = _one_capture(url, "desktop")
    cid = db.run("INSERT INTO captures(website_id,ts,mode,profile,requested_url) VALUES(?,?,?,?,?)", (wid, db.now(), r["mode"], "desktop", url))
    note("primary_capture", "run", "every URL gets a read-only capture",
         f"{capture.FAILURES.get(r['failure'], 'ok') if r['failure'] else 'HTTP ' + str(r['status'])} via {r['mode']}")
    if bad := next((h for h in r["chain"] if h.get("certificate")), None):
        note("certificate", "run", "the site's certificate cannot be trusted; the page was read anyway and nothing was sent", f"{bad['certificate']}: {urlsplit(bad['url']).hostname}")
    analysis = None
    html_path = html_sha = shot_path = shot_sha = None
    if r.get("html"):
        html_path, html_sha = _store(wid, cid, "page_html", "desktop.html", r["html"].encode("utf-8"))
    b = r.get("browser") or {}
    if b.get("screenshot"):
        shot_path, shot_sha = _store(wid, cid, "screenshot", "desktop.png", b["screenshot"])
    elif r.get("fetch_url"):
        note("screenshot", "skip", b.get("error") or "page not reachable")
    final_display = _display_url(url, r)
    if r.get("html") and r["failure"] not in ("dns", "timeout", "policy", "blocked_target"):
        analysis = page.analyze(r["html"], final_display)
    # every page on one platform shares its layout, so a kit fingerprint would match unrelated accounts
    kit = kitdna.fingerprint(analysis) if analysis and not is_hosted(website["domain"]) else None

    # ---- follow-ups (decided)
    budget = int(s.get("max_followups_per_url", 5))
    cloaking = None
    if analysis is not None:
        signals = []
        if analysis.get("js_redirect"):
            signals.append("script redirect")
        if analysis.get("meta_refresh"):
            signals.append("meta refresh")
        if len(analysis.get("text", "")) < 250:
            signals.append("very little visible content")
        if re.search(r"mobile|android|open (this|in) (on )?(your )?phone", analysis.get("text", ""), re.I):
            signals.append("page mentions mobile-only access")
        if signals and s.get("enable_second_profile", True) and budget > 0:
            budget -= 1
            r2 = _one_capture(url, "mobile")
            c2 = db.run("INSERT INTO captures(website_id,ts,mode,profile,requested_url,final_url,status_code,failure_reason) VALUES(?,?,?,?,?,?,?,?)",
                        (wid, db.now(), r2["mode"], "mobile", url, _display_url(url, r2), r2.get("status"), capture.FAILURES.get(r2.get("failure")) if r2.get("failure") else None))
            if r2.get("html"):
                hp2, hh2 = _store(wid, c2, "page_html", "mobile.html", r2["html"].encode("utf-8"))
                db.run("UPDATE captures SET html_path=?, html_sha256=? WHERE id=?", (hp2, hh2, c2))
            if (r2.get("browser") or {}).get("screenshot"):
                p2, h2 = _store(wid, c2, "screenshot", "mobile.png", r2["browser"]["screenshot"])
                db.run("UPDATE captures SET screenshot_path=?, screenshot_sha256=? WHERE id=?", (p2, h2, c2))
            a2 = page.analyze(r2["html"], _display_url(url, r2)) if r2.get("html") else None
            sim = Corpus({"d": analysis.get("text", ""), "m": (a2 or {}).get("text", "")}).sim("d", "m") if a2 else 0.0
            dom1, dom2 = registrable(urlsplit(final_display).hostname or ""), registrable(urlsplit(_display_url(url, r2)).hostname or "")
            detected = bool(a2) and (sim < 0.5 or dom1 != dom2 or (bool(a2.get("payment_page")) != bool(analysis.get("payment_page"))))
            cloaking = {"detected": detected, "similarity": round(sim, 2),
                        "reason": f"mobile profile saw different content (text similarity {sim:.2f}{', different domain ' + dom2 if dom1 != dom2 else ''})" if detected else "same content for both profiles"}
            if detected and a2:
                a2["_url"] = _display_url(url, r2)
                followups.append(a2)
            note("second_profile", "run", "cloaking signals: " + ", ".join(signals), cloaking["reason"])
        else:
            note("second_profile", "skip", "no cloaking signals" if not signals else "disabled or budget exhausted")

        host = registrable(urlsplit(final_display).hostname or "")
        cands = []
        for link in analysis.get("links", []):
            if registrable(urlsplit(link).hostname or "") == host and PAY_LINK.search(urlsplit(link).path or "") and link.rstrip("/") != final_display.rstrip("/"):
                cands.append(link)
        cands = list(dict.fromkeys(cands))[: int(s.get("max_same_site_pages", 2))]
        if cands and budget > 0:
            for link in cands:
                if budget <= 0:
                    break
                budget -= 1
                r3 = _one_capture(link, "desktop")
                c3 = db.run("INSERT INTO captures(website_id,ts,mode,profile,requested_url,final_url,status_code,failure_reason) VALUES(?,?,?,?,?,?,?,?)",
                            (wid, db.now(), r3["mode"], "follow:desktop", link, _display_url(link, r3), r3.get("status"), capture.FAILURES.get(r3.get("failure")) if r3.get("failure") else None))
                if r3.get("html"):
                    p3, h3 = _store(wid, c3, "page_html", "follow.html", r3["html"].encode("utf-8"))
                    db.run("UPDATE captures SET html_path=?, html_sha256=? WHERE id=?", (p3, h3, c3))
                    a3 = page.analyze(r3["html"], _display_url(link, r3))
                    a3["_url"] = _display_url(link, r3)
                    followups.append(a3)
                if (r3.get("browser") or {}).get("screenshot"):
                    p4, h4 = _store(wid, c3, "screenshot", "follow.png", r3["browser"]["screenshot"])
                    db.run("UPDATE captures SET screenshot_path=?, screenshot_sha256=? WHERE id=?", (p4, h4, c3))
                note("same_site_page", "run", "page links to a payment/registration step on the same site", link)
        else:
            note("same_site_page", "skip", "no same-site payment/registration links" if not cands else "budget exhausted")

        qr_results = []
        imgs = list(dict.fromkeys(analysis.get("qr_images", []) + [i for f in followups for i in f.get("qr_images", [])]))
        if imgs and s.get("enable_qr_decode", True) and budget > 0:
            budget -= 1
            for img in imgs[:4]:
                fu, mode, fail = capture.resolve_target(img)
                data = capture.fetch_bytes(fu, mode) if fu else None
                if not data:
                    qr_results.append({"image": img, "error": "image not retrievable"})
                    continue
                _store(wid, cid, "qr_image", f"qr_{abs(hash(img)) % 10**8}.img", data)
                for d in capture.decode_qr(data):
                    qr_results.append({"image": img, **d})
            note("qr_decode", "run", f"{len(imgs)} QR/payment image(s) on the page",
                 "; ".join(f"{q.get('upi') or q.get('error') or q.get('text', '')[:40]}" for q in qr_results)[:300])
        else:
            note("qr_decode", "skip", "no QR/payment images" if not imgs else "disabled or budget exhausted")
    else:
        qr_results = []
        note("follow_ups", "skip", "page not available: " + (capture.FAILURES.get(r["failure"], "") or "no content"))

    known = config.known()
    dom = website["domain"]
    official = dom in known.get("platform_domains", []) or any(dom in offs for offs in known.get("protected_brands", {}).values())
    hosted = is_hosted(dom) or on_shared_host(dom)
    if s.get("enable_domain_lookups", True) and not official and not hosted:
        intel = domain_intel.lookup(dom, force=True)
        note("domain_lookups", "run", "RDAP, DNS, ASN and TLS for a non-whitelisted domain",
             f"source: {intel.get('_source')}; registrar {intel.get('summary', {}).get('registrar') or '?'}; IP {intel.get('summary', {}).get('ip') or '?'}")
    else:
        note("domain_lookups", "skip", "page on a shared platform; the domain is the platform's" if hosted else "official/whitelisted domain" if official else "disabled")

    chain_hosts = set() if r.get("mode") == "demo_replica" else {registrable(urlsplit(h["url"]).hostname or "") for h in r.get("chain", [])}
    related = sorted((chain_hosts | set((analysis or {}).get("external_domains", []))) - {dom, dom.split("/")[0], ""})
    related = [d for d in related if d not in known.get("platform_domains", []) and not re.fullmatch(r"[\d.]+", d)]
    note("related_domains", "run" if related else "skip", "domains reached by redirect or referenced on the page", ", ".join(related[:10]))

    page_ids = sorted(set((analysis or {}).get("contacts", {}).get("upi", [])) | {q["upi"] for q in qr_results if q.get("upi")})
    chain = [{**h, "url": _display_url(url, {"mode": r.get("mode"), "final_url": h["url"]})} for h in r.get("chain", [])]
    db.run("UPDATE captures SET final_url=?, status_code=?, redirect_chain=?, title=?, text_excerpt=?, html_path=?, html_sha256=?, "
           "screenshot_path=?, screenshot_sha256=?, failure_reason=?, elements=?, kit=?, payment=?, planner_log=?, followups=?, ip=? WHERE id=?",
           (final_display, r.get("status"), db.j(chain), (analysis or {}).get("title") or (b.get("title") if b else None),
            ((analysis or {}).get("text") or "")[:4000], html_path, html_sha, shot_path, shot_sha,
            capture.FAILURES.get(r["failure"]) if r.get("failure") else None,
            db.j({k: v for k, v in (analysis or {}).items() if not k.startswith("_") and k != "text"}), db.j(kit),
            db.j({"qr": qr_results, "page_identifiers": page_ids}), db.j(log),
            db.j([{k: v for k, v in f.items() if not k.startswith("_") or k == "_url"} for f in followups]), r.get("ip"), cid))
    audit.log(username, "capture", url, f"capture={cid} mode={r['mode']} failure={r.get('failure')} screenshot_sha256={shot_sha}")
    return {"capture_id": cid, "analysis": analysis, "followups": followups, "qr": qr_results, "kit": kit,
            "cloaking": cloaking, "log": log, "related": related, "seconds": round(time.perf_counter() - t0, 2)}
