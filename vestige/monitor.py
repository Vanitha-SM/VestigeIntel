"""Periodic monitoring and change alerts (requirement p)."""
from __future__ import annotations

import difflib
import hashlib
import threading
import time

from . import audit, config, db, pipeline, register

SEVERITY = {"availability": "high", "payment_identifiers": "high", "payment_gateway": "high", "blacklist": "high",
            "ip": "medium", "hosting": "medium", "nameservers": "medium", "mx": "low", "registrar": "medium",
            "certificate": "medium", "content": "medium", "contacts": "high", "related_domains": "medium"}


def snapshot(wid: int) -> dict:
    w = db.one("SELECT * FROM websites WHERE id=?", (wid,))
    cap = db.one("SELECT * FROM captures WHERE website_id=? AND profile='desktop' ORDER BY id DESC LIMIT 1", (wid,)) or {}
    intel = db.one("SELECT data FROM domain_intel WHERE domain=?", (w["domain"],))
    s = ((db.unj(intel["data"], {}) if intel else {}) or {}).get("summary") or {}
    a = db.one("SELECT payment FROM assessments WHERE website_id=? AND current=1", (wid,))
    table = ((db.unj(a["payment"], {}) if a else {}) or {}).get("table") or {}
    log = db.unj(cap.get("planner_log"), []) or []
    contacts = (db.unj(cap.get("elements"), {}) or {}).get("contacts") or {}
    related = next((x["result"] for x in log if x["step"] == "related_domains"), "")
    return {
        "availability": cap.get("failure_reason") or f"HTTP {cap.get('status_code')}",
        "ip": s.get("ip"), "hosting": f"{s.get('hosting_org')} {s.get('asn')}", "nameservers": ",".join(sorted(s.get("nameservers") or [])),
        "mx": ",".join(sorted(s.get("mx") or [])), "registrar": s.get("registrar"), "certificate": s.get("tls_fingerprint"),
        "content": hashlib.sha256((cap.get("text_excerpt") or "").encode()).hexdigest()[:16],
        "payment_gateway": table.get("Gateway Domain"), "payment_identifiers": ",".join(table.get("Payment identifiers") or []),
        "contacts": ", ".join(sorted({v for k in ("phone", "whatsapp", "telegram", "email") for v in contacts.get(k, [])})),
        "related_domains": related, "_text": cap.get("text_excerpt") or "", "blacklist": register.blacklist_status(w["domain"])["status"],
    }


def _reworded(before: str, after: str) -> bool:
    """True if the page says something else now. A clock, a counter or a rotating line of text is not a change worth an alert."""
    if not before or not after:
        return before != after
    alike = difflib.SequenceMatcher(None, before.split(), after.split(), autojunk=False).ratio()
    return alike < float((config.settings().get("monitoring") or {}).get("content_similarity", 0.9))


def check(wid: int, username: str = "monitor") -> list[dict]:
    before = snapshot(wid)
    pipeline.analyse_website(wid, username)
    after = snapshot(wid)
    alerts = []
    was, now = before.pop("_text"), after.pop("_text")
    if not _reworded(was, now):
        after["content"] = before["content"]
    for k, v in after.items():
        if before.get(k) != v and not (before.get(k) in (None, "", "None None") and v in (None, "", "None None")):
            detail = f"{k.replace('_', ' ')} changed: {before.get(k) or '—'} → {v or '—'}"
            db.run("INSERT INTO alerts(website_id,ts,kind,severity,detail) VALUES(?,?,?,?,?)", (wid, db.now(), k, SEVERITY.get(k, "low"), detail))
            alerts.append({"kind": k, "detail": detail})
    audit.log(username, "monitor_check", str(wid), f"alerts={len(alerts)}")
    return alerts


def run_all(jid: str | None, username: str = "monitor") -> dict:
    ws = [r["id"] for r in db.rows("SELECT id FROM websites WHERE monitored=1")]
    total = 0
    for n, wid in enumerate(ws, 1):
        pipeline.progress(jid, f"monitoring {n}/{len(ws)}")
        total += len(check(wid, username))
    pipeline.recompute_campaigns(username)
    db.kv_set("last_monitor", {"ts": db.now(), "websites": len(ws), "alerts": total})
    return {"websites": len(ws), "alerts": total}


_started = False


def start_scheduler() -> None:
    global _started
    minutes = int(config.settings().get("monitoring", {}).get("interval_minutes") or 0)
    if minutes <= 0 or _started:
        return
    _started = True

    def loop():
        while True:
            time.sleep(minutes * 60)
            try:
                pipeline.start_job("scheduled monitoring", run_all, "scheduler")
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=loop, daemon=True).start()
