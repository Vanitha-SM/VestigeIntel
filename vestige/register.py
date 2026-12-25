"""Local intelligence register, blacklist sources and indicator correlation (requirements c and f)."""
from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

from . import audit, config, db
from .extract import is_hosted, registrable
from .lookalike import brand_match, compare

DOMAIN_STATUSES = ["New", "Previously Reported", "Blacklisted", "Under Monitoring", "Previously Actioned", "Whitelisted or Benign"]
BLACKLIST_STATUSES = ["Confirmed Blacklisted", "Reported", "Suspected", "Not Found", "Unknown"]


def seed_from_file(path: Path, username: str = "system") -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    n_reg = n_bl = 0
    for r in data.get("register", []):
        upsert_register(r["value"], r.get("kind", "domain"), r["status"], r.get("category", ""), r.get("source", "seed"),
                        r.get("action_detail", ""), r.get("notes", ""), r.get("first_seen"))
        n_reg += 1
    for b in data.get("blacklist", []):
        add_blacklist(b["value"], b.get("kind", "domain"), b["source"], b.get("listed_at") or db.now(), b.get("reason", ""),
                      float(b.get("confidence", 0.8)), b.get("status", "Confirmed Blacklisted"))
        n_bl += 1
    audit.log(username, "seed_register", str(path), f"register={n_reg} blacklist={n_bl}")
    return {"register": n_reg, "blacklist": n_bl}


def upsert_register(value: str, kind: str, status: str, category: str = "", source: str = "officer",
                    action_detail: str = "", notes: str = "", first_seen: str | None = None) -> None:
    if status not in DOMAIN_STATUSES:
        raise ValueError(f"status must be one of {DOMAIN_STATUSES}")
    v = registrable(value) if kind == "domain" else value.lower()
    db.run("INSERT INTO register(value,kind,status,category,source,first_seen,last_seen,action_detail,notes) "
           "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(value,kind) DO UPDATE SET status=excluded.status, "
           "category=excluded.category, source=excluded.source, last_seen=excluded.last_seen, "
           "action_detail=excluded.action_detail, notes=excluded.notes",
           (v, kind, status, category, source, first_seen or db.now(), db.now(), action_detail, notes))


def add_blacklist(value: str, kind: str, source: str, listed_at: str, reason: str, confidence: float, status: str) -> None:
    if status not in BLACKLIST_STATUSES[:3]:
        raise ValueError("blacklist entries must be Confirmed Blacklisted, Reported or Suspected")
    v = registrable(value) if kind == "domain" else value.lower()
    if db.one("SELECT 1 FROM blacklist WHERE value=? AND source=?", (v, source)):
        db.run("UPDATE blacklist SET listed_at=?, reason=?, confidence=?, status=? WHERE value=? AND source=?",
               (listed_at, reason, confidence, status, v, source))
    else:
        db.run("INSERT INTO blacklist(value,kind,source,listed_at,reason,confidence,status) VALUES(?,?,?,?,?,?,?)",
               (v, kind, source, listed_at, reason, confidence, status))


def import_list(name: str, text: str, confidence: float, status: str, reason: str, username: str) -> int:
    """Import an authorised blacklist as plain text / CSV (one domain or URL per line; first column used)."""
    n = 0
    for line in text.splitlines():
        line = line.strip().split(",")[0].strip()
        if not line or line.startswith("#"):
            continue
        host = re.sub(r"^[a-z]+://", "", line, flags=re.I).split("/")[0]
        if "." not in host:
            continue
        add_blacklist(host, "domain", name, db.now(), reason, confidence, status)
        n += 1
    db.run("INSERT INTO feeds(name,url,kind,confidence,last_refresh,count) VALUES(?,?,?,?,?,?) "
           "ON CONFLICT(name) DO UPDATE SET last_refresh=excluded.last_refresh, count=excluded.count",
           (name, "upload", "domain_list", confidence, db.now(), n))
    audit.log(username, "import_blacklist", name, f"entries={n}")
    return n


def refresh_feeds(username: str) -> list[dict]:
    """Pull configured public feeds (settings.yaml: threat_feeds). Only when live lookups are allowed."""
    s = config.settings()
    if not s["network"].get("allow_live_lookups"):
        return [{"error": "live lookups disabled in settings.yaml (network.allow_live_lookups)"}]
    out = []
    for f in s.get("threat_feeds", []) or []:
        try:
            with urllib.request.urlopen(f["url"], timeout=30) as r:
                text = r.read(20_000_000).decode("utf-8", "replace")
            n = import_list(f["name"], text, float(f.get("confidence", 0.6)), f.get("status", "Reported"),
                            f.get("reason", "public threat feed"), username)
            out.append({"feed": f["name"], "entries": n})
        except Exception as e:  # noqa: BLE001
            out.append({"feed": f["name"], "error": str(e)[:200]})
    return out


# --------------------------------------------------------------- correlation
def blacklist_status(domain: str) -> dict:
    d = registrable(domain)
    hits = db.rows("SELECT * FROM blacklist WHERE value=? ORDER BY confidence DESC", (d,))
    if hits:
        best = hits[0]
        return {"status": best["status"], "source": best["source"], "listed_at": best["listed_at"], "reason": best["reason"],
                "confidence": best["confidence"], "all_sources": [{k: h[k] for k in ("source", "status", "listed_at", "confidence")} for h in hits]}
    if not db.one("SELECT 1 FROM blacklist LIMIT 1"):
        return {"status": "Unknown", "source": None, "reason": "no blacklist sources loaded"}
    return {"status": "Not Found", "source": None}


def domain_status(domain: str, exclude_complaint: str | None = None) -> dict:
    """Register status. 'Previously Reported' means named in an EARLIER batch, the register or a feed;
    repeats inside the latest batch are reported separately as same_batch_complaints."""
    d = registrable(domain)
    k = config.known()
    reg = db.one("SELECT * FROM register WHERE value=? AND kind='domain'", (d,))
    bl = blacklist_status(d)
    rows_ = db.rows("SELECT DISTINCT wc.complaint_id, c.batch_id FROM websites w JOIN website_complaints wc ON wc.website_id=w.id "
                    "JOIN complaints c ON c.complaint_id=wc.complaint_id WHERE w.domain=?", (d,)) if is_hosted(d) else \
            db.rows("SELECT DISTINCT i.complaint_id, c.batch_id FROM indicators i JOIN complaints c ON c.complaint_id=i.complaint_id "
                    "WHERE i.type='domain' AND i.normalized=? AND i.role!='complainant'", (d,))
    complaints = [r["complaint_id"] for r in rows_]
    latest = max((r["batch_id"] or 0 for r in rows_), default=0)
    earlier = [r["complaint_id"] for r in rows_ if (r["batch_id"] or 0) < latest and r["complaint_id"] != exclude_complaint]
    same_batch = [r["complaint_id"] for r in rows_ if (r["batch_id"] or 0) == latest]
    if d in k.get("platform_domains", []) or any(d in offs for offs in k.get("protected_brands", {}).values()):
        status = "Whitelisted or Benign"
    elif reg and reg["status"] == "Whitelisted or Benign":
        status = reg["status"]
    elif bl["status"] == "Confirmed Blacklisted" or (reg and reg["status"] == "Blacklisted"):
        status = "Blacklisted"
    elif reg and reg["status"] in ("Previously Actioned", "Under Monitoring", "Previously Reported"):
        status = reg["status"]
    elif earlier or bl["status"] in ("Reported", "Suspected"):
        status = "Previously Reported"
    else:
        status = "New"
    return {"domain": d, "status": status, "register": reg, "blacklist": bl, "complaints": complaints,
            "prior_complaints": len(earlier), "same_batch_complaints": len(same_batch)}


def lookalikes(domain: str) -> dict:
    d = registrable(domain)
    if is_hosted(d):
        return {"brand": None, "known_variants": []}
    brand = brand_match(d)
    known = [r["value"] for r in db.rows("SELECT value FROM register WHERE kind='domain' AND status!='Whitelisted or Benign'")]
    known += [r["value"] for r in db.rows("SELECT DISTINCT value FROM blacklist WHERE kind='domain' LIMIT 20000")]
    variants = []
    for other in set(known):
        if other == d:
            continue
        m = compare(d, other)
        if m:
            variants.append({"domain": other, "method": m, "status": domain_status(other)["status"]})
    return {"brand": brand, "known_variants": variants[:25]}


def repeated(type_: str, value: str, exclude_complaint: str | None = None) -> list[str]:
    return [r["complaint_id"] for r in db.rows(
        "SELECT DISTINCT complaint_id FROM indicators WHERE type=? AND normalized=? AND role!='complainant'",
        (type_, value)) if r["complaint_id"] != exclude_complaint]
