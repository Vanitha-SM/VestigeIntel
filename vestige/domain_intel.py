"""Domain & infrastructure intelligence (requirement e).

Live mode (network.allow_live_lookups: true): RDAP (registrar, dates, status, abuse contact),
DNS A/AAAA/NS/MX/CNAME, ASN + organisation (Team Cymru DNS), CDN detection, TLS certificate.
Offline mode: sample_data/intel_fixtures.json, every record labelled "Simulated fixture data".
Failures are recorded per field, never guessed. Every lookup is kept in intel_history so
monitoring can show historical DNS/IP relationships from our own observations.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import config, db
from .capture import tls_info
from .extract import is_hosted, on_shared_host, registrable

FIXTURES = config.ROOT / "sample_data" / "intel_fixtures.json"
PRIVACY = ("redacted", "privacy", "proxy", "whoisguard", "withheld", "data protected", "not disclosed", "domains by proxy")
CDN_ORGS = ("cloudflare", "akamai", "fastly", "amazon cloudfront", "google", "incapsula", "sucuri", "stackpath")


def _fixtures() -> dict:
    if FIXTURES.exists():
        return json.loads(FIXTURES.read_text(encoding="utf-8"))
    return {}


RDAP_GAP = 1.2                  # rdap.org allows about ten requests in ten seconds
_rdap_turn, _rdap_last = threading.Lock(), [0.0]


def _rdap_open(req: urllib.request.Request) -> bytes:
    """One request at a time, spaced out. If the service still asks us to slow down, wait as told (up to 30 s) and try once more."""
    for last_try in (False, True):
        with _rdap_turn:
            time.sleep(max(0.0, _rdap_last[0] + RDAP_GAP - time.monotonic()))
            _rdap_last[0] = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or last_try:
                raise
            wait = e.headers.get("Retry-After") or ""
            time.sleep(min(30, int(wait)) if wait.isdigit() else 10)
    raise AssertionError("unreachable")


def _rdap(domain: str) -> dict:
    req = urllib.request.Request(f"https://rdap.org/domain/{domain}", headers={"Accept": "application/rdap+json", "User-Agent": "rdap-client/1.0"})
    data = json.loads(_rdap_open(req).decode("utf-8"))
    out = {"status": data.get("status", []), "nameservers_rdap": [n.get("ldhName", "").lower() for n in data.get("nameservers", [])]}
    for ev in data.get("events", []):
        a = ev.get("eventAction")
        if a == "registration":
            out["created"] = ev.get("eventDate")
        elif a == "expiration":
            out["expires"] = ev.get("eventDate")
        elif a == "last changed":
            out["updated"] = ev.get("eventDate")

    def vcard(ent):
        vals = {}
        for item in (ent.get("vcardArray") or [None, []])[1]:
            if item[0] in ("fn", "org", "email", "tel", "adr"):
                vals[item[0]] = item[3] if not isinstance(item[3], list) else " ".join(str(x) for x in item[3] if x)
        return vals

    stack = list(data.get("entities", []))
    while stack:
        ent = stack.pop()
        roles = ent.get("roles", [])
        v = vcard(ent)
        if "registrar" in roles:
            out["registrar"] = v.get("fn") or v.get("org")
            for sub in ent.get("entities", []):
                if "abuse" in sub.get("roles", []):
                    sv = vcard(sub)
                    out["abuse_email"] = sv.get("email")
                    out["abuse_phone"] = sv.get("tel")
        if "registrant" in roles:
            out["registrant"] = {k: v.get(k) for k in ("fn", "org", "adr") if v.get(k)}
            out["legal_email"] = v.get("email")
        if "abuse" in roles and not out.get("abuse_email"):
            out["abuse_email"] = v.get("email")
        stack.extend(e for e in ent.get("entities", []) if "abuse" not in e.get("roles", []))
    reg_text = json.dumps(out.get("registrant", {})).lower()
    out["privacy_protected"] = (not out.get("registrant")) or any(p in reg_text for p in PRIVACY)
    return out


def _dns(domain: str) -> dict:
    import dns.resolver
    r = dns.resolver.Resolver()
    r.lifetime = 8

    def ask(rt: str) -> tuple[list[str], str | None]:
        try:
            return sorted(str(x).rstrip(".").lower() for x in r.resolve(domain if rt != "CNAME" else "www." + domain, rt)), None
        except dns.resolver.NoAnswer:              # the server answered: there is no such record
            return [], None
        except Exception as e:  # noqa: BLE001
            return [], type(e).__name__
    types = ("A", "AAAA", "NS", "MX", "CNAME")
    with ThreadPoolExecutor(len(types)) as pool:   # a slow DNS server then costs one wait, not five
        answers = dict(zip(types, pool.map(ask, types)))
    out = {rt: a[0] for rt, a in answers.items()}
    if errors := {rt: a[1] for rt, a in answers.items() if a[1] and rt != "CNAME"}:
        out["errors"] = errors
    if "A" in out.get("errors", {}):
        out["A_error"] = out["errors"]["A"]
    return out


def _tls(domain: str) -> dict:
    """Certificate of the bare domain or, when that one fails, of its www address. `host` says which one was read."""
    first = {**tls_info(domain), "host": domain}
    if not first.get("error"):
        return first
    www = {**tls_info("www." + domain), "host": "www." + domain}
    return {**www, "bare_domain_error": first["error"]} if not www.get("error") else first


def _asn(ip: str) -> dict:
    import dns.resolver
    try:
        rev = ".".join(reversed(ip.split(".")))
        txt = str(dns.resolver.resolve(f"{rev}.origin.asn.cymru.com", "TXT")[0]).strip('"')
        asn, prefix, cc = [x.strip() for x in txt.split("|")[:3]]
        org_txt = str(dns.resolver.resolve(f"AS{asn.split()[0]}.asn.cymru.com", "TXT")[0]).strip('"')
        org = org_txt.split("|")[-1].strip()
        return {"asn": f"AS{asn.split()[0]}", "prefix": prefix, "country": cc, "org": org}
    except Exception as e:  # noqa: BLE001
        return {"error": type(e).__name__}


def lookup(domain: str, force: bool = False) -> dict:
    d = registrable(domain)
    if is_hosted(d) or on_shared_host(d):
        return {"domain": d, "note": "page on a shared platform; registration and hosting belong to the platform", "summary": {},
                "_source": "not applicable", "_ts": db.now()}
    cached = db.one("SELECT * FROM domain_intel WHERE domain=?", (d,))
    if cached and not force:
        return {**db.unj(cached["data"], {}), "_source": cached["source"], "_ts": cached["ts"]}
    if config.settings()["network"].get("allow_live_lookups"):
        data, source = {"domain": d}, "live"

        def attempt(fn) -> dict:
            try:
                return fn(d)
            except Exception as e:  # noqa: BLE001
                return {"error": f"{type(e).__name__}: {str(e)[:150]}"}
        parts = {"rdap": _rdap, "dns": _dns, "tls": _tls}
        with ThreadPoolExecutor(len(parts)) as pool:
            data.update(zip(parts, pool.map(attempt, parts.values())))
        a = (data.get("dns") or {}).get("A") or []
        data["ip"] = a[0] if a else None
        data["asn"] = _asn(a[0]) if a else {"error": "no A record"}
    else:
        fx = _fixtures().get(d)
        if fx and "after_change" in fx:            # the demo's "change this site" button, still labelled as fixture data
            later = fx.pop("after_change")
            fx = {**fx, **later} if db.kv_get("demo_change") else fx
        if not fx:
            data, source = {"domain": d, "note": "no fixture for this domain and live lookups are disabled"}, "unavailable"
        else:
            fx = json.loads(json.dumps(fx))
            rd = fx.get("rdap") or {}
            for key, target in (("created_days_ago", "created"), ("expires_in_days", "expires")):
                if key in rd:
                    from datetime import timedelta
                    delta = timedelta(days=rd.pop(key))
                    when = datetime.now(timezone.utc) - delta if target == "created" else datetime.now(timezone.utc) + delta
                    rd[target] = when.replace(microsecond=0).isoformat()
            tl = fx.get("tls") or {}
            if "issued_days_ago" in tl:
                from datetime import timedelta
                nb = datetime.now(timezone.utc) - timedelta(days=tl.pop("issued_days_ago"))
                tl["not_before"], tl["not_after"] = nb.replace(microsecond=0).isoformat(), (nb + timedelta(days=90)).replace(microsecond=0).isoformat()
            data, source = {"domain": d, **fx, "label": "Simulated fixture data"}, "fixture"
    data["summary"] = summarise(data)
    db.run("INSERT INTO domain_intel(domain,ts,source,data) VALUES(?,?,?,?) ON CONFLICT(domain) DO UPDATE SET "
           "ts=excluded.ts, source=excluded.source, data=excluded.data", (d, db.now(), source, db.j(data)))
    db.run("INSERT INTO intel_history(domain,ts,data) VALUES(?,?,?)", (d, db.now(), db.j(data["summary"])))
    return {**data, "_source": source, "_ts": db.now()}


def summarise(data: dict) -> dict:
    rd, dn, asn, tls = data.get("rdap") or {}, data.get("dns") or {}, data.get("asn") or {}, data.get("tls") or {}
    created = rd.get("created")
    age = None
    if created:
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(created.replace("Z", "+00:00"))).days
        except ValueError:
            age = None
    org = (asn.get("org") or "").lower()
    ns = dn.get("NS") or rd.get("nameservers_rdap") or []
    cert_age = None
    if tls.get("not_before"):
        try:
            cert_age = (datetime.now(timezone.utc) - datetime.fromisoformat(tls["not_before"])).days
        except ValueError:
            pass
    expired_tls = False
    if tls.get("not_after"):
        try:
            expired_tls = datetime.fromisoformat(tls["not_after"]) < datetime.now(timezone.utc)
        except ValueError:
            pass
    return {
        "registrar": rd.get("registrar"), "created": created, "expires": rd.get("expires"), "age_days": age,
        "status": rd.get("status"), "abuse_email": rd.get("abuse_email"), "legal_email": rd.get("legal_email"),
        "registrant": None if rd.get("privacy_protected") else (rd.get("registrant") or {}).get("org") or (rd.get("registrant") or {}).get("fn"),
        "privacy_protected": rd.get("privacy_protected") if rd and "error" not in rd else None,
        "ip": data.get("ip"), "ipv6": (dn.get("AAAA") or [None])[0], "nameservers": ns, "mx": dn.get("MX") or [],
        "asn": asn.get("asn"), "hosting_org": asn.get("org"), "country": asn.get("country"),
        "cdn": next((c for c in CDN_ORGS if c in org), None) or next(("cloudflare" for n in ns if "cloudflare" in n), None),
        "tls_issuer": tls.get("issuer"), "tls_valid_from": tls.get("not_before"), "tls_valid_to": tls.get("not_after"),
        "tls_fingerprint": tls.get("fingerprint"), "tls_self_signed": tls.get("self_signed"),
        "tls_hostname_mismatch": tls.get("hostname_mismatch"), "tls_expired": tls.get("expired") or expired_tls,
        "tls_missing": tls.get("missing"), "tls_cert_age_days": cert_age, "tls_checked": bool(tls) and not tls.get("unreachable"),
    }


def history(domain: str) -> list[dict]:
    return [{"ts": r["ts"], **db.unj(r["data"], {})} for r in db.rows(
        "SELECT ts,data FROM intel_history WHERE domain=? ORDER BY id", (registrable(domain),))]


def infra_neighbours(domain: str) -> dict:
    """Other domains sharing IP, nameserver set, certificate or registrant, now or earlier (requirement m)."""
    d = registrable(domain)
    me = (lookup(d).get("summary") or {})
    out = {"ip": [], "nameservers": [], "certificate": [], "registrant": [], "past_ip": []}
    if not me:
        return out
    for r in db.rows("SELECT domain, data FROM domain_intel WHERE domain!=?", (d,)):
        s = (db.unj(r["data"], {}) or {}).get("summary") or {}
        if me.get("ip") and s.get("ip") == me["ip"]:
            out["ip"].append(r["domain"])
        if me.get("nameservers") and sorted(s.get("nameservers") or []) == sorted(me["nameservers"]):
            out["nameservers"].append(r["domain"])
        if me.get("tls_fingerprint") and s.get("tls_fingerprint") == me["tls_fingerprint"]:
            out["certificate"].append(r["domain"])
        if me.get("registrant") and (s.get("registrant") or "").lower() == me["registrant"].lower():
            out["registrant"].append(r["domain"])
    seen: dict[str, set[str]] = {}
    for r in db.rows("SELECT domain, data FROM intel_history"):
        if ip := (db.unj(r["data"], {}) or {}).get("ip"):
            seen.setdefault(ip, set()).add(r["domain"])
    out["past_ip"] = sorted({o for ds in seen.values() if d in ds for o in ds} - {d} - set(out["ip"]))
    return out
