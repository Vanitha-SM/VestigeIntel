"""Read-only website capture in a disposable, isolated browser context.

Guarantees: no form submission, no clicks, no credential/payment entry, no CAPTCHA bypass, no downloads.
Private/loopback/link-local/metadata addresses are refused on every hop (SSRF protection), except the
explicitly configured offline demo replicas, which are labelled capture_mode=demo_replica.
"""
from __future__ import annotations

import io
import ipaddress
import re
import socket
import ssl
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit, parse_qs

from . import config
from .extract import registrable

FAILURES = {
    "dns": "DNS resolution failure",
    "timeout": "Timeout",
    "unavailable": "Page unavailable",
    "denied": "Access denied",
    "captcha": "CAPTCHA/bot protection",
    "geo": "Geo-blocked",
    "login": "Login required",
    "private": "Private profile",
    "suspended": "Account suspended",
    "expired": "Domain expired",
    "policy": "Not captured: external capture disabled by configuration",
    "blocked_target": "Not captured: target resolves to a private/reserved address",
}
BODY_SIGNS = [
    ("captcha", r"captcha|verify you are human|cf-challenge|are you a robot|attention required! \| cloudflare|ddos-guard"),
    ("suspended", r"account (has been |is )?suspended|this account is suspended|account terminated|suspended page"),
    ("private", r"this account is private|this profile is private|content isn't available right now"),
    ("login", r"log ?in to (continue|see|view)|you must log in|sign in to continue"),
    ("expired", r"this domain (has expired|is for sale|may be for sale)|domain expired|renew this domain|parked free|buy this domain"),
    ("geo", r"not available in your (country|region)|geo.?blocked|access from your country"),
]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _is_public(host: str) -> tuple[bool, str]:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False, "dns"
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False, "blocked_target"
    return True, infos[0][4][0]


def _demo_origin() -> tuple[str, str, int] | None:
    demo = config.settings().get("demo_hosts") or {}
    if not demo.get("enabled"):
        return None
    p = urlsplit(demo["base_url"])
    return p.scheme, (p.hostname or "").lower(), p.port or (443 if p.scheme == "https" else 80)


def hop_allowed(url: str, mode: str) -> tuple[bool, str | None, str | None]:
    """Policy for every request/redirect hop. Returns (allowed, failure_key, resolved_ip).
    demo_replica: only the exact replica origin; anything else falls back to the live policy."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False, "blocked_target", None
    if mode == "demo_replica":
        origin = _demo_origin()
        port = p.port or (443 if p.scheme == "https" else 80)
        if origin and (p.scheme, p.hostname.lower(), port) == origin:
            return True, None, None
    if not config.settings()["network"].get("allow_external_capture"):
        return False, "policy", None
    ok, info = _is_public(p.hostname)
    return (True, None, info) if ok else (False, info, None)


def resolve_target(url: str) -> tuple[str | None, str, str | None]:
    """Return (fetch_url, mode, failure_key). mode is live or demo_replica."""
    s = config.settings()
    parts = urlsplit(url if "://" in url else "http://" + url)
    host = (parts.hostname or "").lower()
    demo = s.get("demo_hosts") or {}
    if demo.get("enabled"):
        mapping = demo.get("map") or {}
        key = host if host in mapping else registrable(host) if registrable(host) in mapping else None
        if key:
            path = parts.path if parts.path not in ("", "/") else "/"
            q = ("?" + parts.query) if parts.query else ""
            return demo["base_url"].rstrip("/") + mapping[key] + path + q, "demo_replica", None
    if not s["network"].get("allow_external_capture"):
        return None, "live", "policy"
    return parts.geturl(), "live", None


YOUR_ACCOUNT = r"your [\w ]{0,30}account (has been |is |will be |was )?suspended"      # what a phishing page tells its visitor
SHORT_PAGE = 1000                                                    # characters; a page that only checks for robots says little else


def classify_body(status: int | None, text: str, platform: bool = False) -> str | None:
    """Why this is not the page we came for, or None. `platform` = the page is on a site such as Instagram, whose own sign-in box is a wall.

    Anywhere else, a page with its own box for a password, OTP or card number is the evidence, whatever words are around it.
    """
    from . import page
    low = (text or "").lower()[:50000]
    p = page.parse(text or "")
    answered = status is None or status < 400
    evidence = answered and not platform and page.asks_for_secrets(p)
    visible = len(" ".join(p.text_parts))
    for key, pat in BODY_SIGNS:
        found = re.search(pat, re.sub(YOUR_ACCOUNT, "", low) if key == "suspended" else low)
        if not found or evidence or (key == "captcha" and answered and visible > SHORT_PAGE):
            continue
        return key
    if status in (401, 403):
        return "denied"
    if status == 451:
        return "geo"
    if status in (404, 410) or (status and status >= 500):
        return "unavailable"
    return None


def _certificate_problem(e: urllib.error.URLError) -> str | None:
    """Why the site's certificate was refused, or None if the failure was something else."""
    if not isinstance(e.reason, ssl.SSLCertVerificationError):
        return None
    msg = str(e.reason)
    return ("self-signed" if "self-signed" in msg or "self signed" in msg else "expired" if "expired" in msg else
            "for another site" if "mismatch" in msg or "doesn't match" in msg else "not from a trusted issuer")


def http_fetch(url: str, mode: str, profile: str = "desktop") -> dict:
    """Follow redirects manually so every hop is recorded and SSRF-checked.

    A certificate that cannot be trusted is recorded on the hop and the page is still read: nothing is sent to it, and it is evidence.
    """
    s = config.settings()["network"]
    ua = s["user_agents"].get(profile, s["user_agents"]["desktop"])
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    untrusting = ssl.create_default_context()
    untrusting.check_hostname, untrusting.verify_mode = False, ssl.CERT_NONE
    unchecked = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=untrusting))
    chain, cur, ip = [], url, None
    t0 = time.perf_counter()
    for _ in range(int(s.get("max_redirects", 8)) + 1):
        ok, fail_key, resolved = hop_allowed(cur, mode)
        if not ok:
            return {"chain": chain, "final_url": cur, "status": None, "failure": fail_key, "body": b"", "ip": ip,
                    "elapsed": time.perf_counter() - t0, "headers": {}}
        ip = ip or resolved
        req = urllib.request.Request(cur, headers={"User-Agent": ua, "Accept": "text/html,*/*;q=0.8", "Accept-Language": "en-IN,en;q=0.9"})
        bad_cert = None
        try:
            try:
                resp = opener.open(req, timeout=s.get("timeout_seconds", 12))
            except urllib.error.URLError as e:
                if not (bad_cert := _certificate_problem(e)):
                    raise
                resp = unchecked.open(req, timeout=s.get("timeout_seconds", 12))
            status, headers = resp.status, dict(resp.headers)
            body = resp.read(int(s.get("max_body_bytes", 3_000_000)))
        except urllib.error.HTTPError as e:
            status, headers = e.code, dict(e.headers or {})
            body = e.read(int(s.get("max_body_bytes", 3_000_000))) if hasattr(e, "read") else b""
        except (socket.timeout, TimeoutError):
            return {"chain": chain, "final_url": cur, "status": None, "failure": "timeout", "body": b"", "ip": ip,
                    "elapsed": time.perf_counter() - t0, "headers": {}}
        except urllib.error.URLError as e:
            reason = str(e.reason)
            key = "dns" if isinstance(e.reason, socket.gaierror) or "getaddrinfo" in reason else \
                  "timeout" if "timed out" in reason else "unavailable"
            return {"chain": chain, "final_url": cur, "status": None, "failure": key, "body": b"", "ip": ip,
                    "elapsed": time.perf_counter() - t0, "headers": {}, "error": reason[:200]}
        chain.append({"url": cur, "status": status, **({"certificate": bad_cert} if bad_cert else {})})
        loc = headers.get("Location") or headers.get("location")
        if status in (301, 302, 303, 307, 308) and loc:
            cur = urljoin(cur, loc)
            continue
        return {"chain": chain, "final_url": cur, "status": status, "failure": None, "body": body, "ip": ip,
                "elapsed": time.perf_counter() - t0, "headers": {k: v for k, v in headers.items() if k.lower() in (
                    "server", "content-type", "x-powered-by", "cf-ray", "via", "x-cache", "strict-transport-security")}}
    return {"chain": chain, "final_url": cur, "status": None, "failure": "unavailable", "body": b"", "ip": ip,
            "elapsed": time.perf_counter() - t0, "headers": {}, "error": "too many redirects"}


BROWSER_ARGS = ["--disable-extensions", "--no-first-run"]
_browser_check: dict = {"at": 0.0, "result": None}


def _launch_test() -> str | None:
    """Start and close the browser captures use. None = it works, otherwise the reason it does not."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "Playwright is not installed"
    try:
        with sync_playwright() as p:
            p.chromium.launch(headless=True, args=BROWSER_ARGS).close()
        return None
    except Exception as e:  # noqa: BLE001
        if "Executable doesn't exist" in str(e):
            return "Chromium is missing or the wrong version; run: python -m playwright install chromium"
        return f"Chromium did not start: {str(e)[:200]}"


def browser_status(retry_after: float = 60) -> dict:
    """Can screenshots be taken? Launches the browser, because the package alone does not prove it is there.

    A working browser is remembered until restart; a failure is checked again after `retry_after` seconds.
    """
    if not config.settings()["planner"].get("use_browser_screenshots", True):
        return {"available": False, "reason": "switched off in settings"}
    last = _browser_check["result"]
    if last is None or (not last["available"] and time.monotonic() - _browser_check["at"] >= retry_after):
        reason = _launch_test()
        last = {"available": reason is None, "reason": reason}
        _browser_check.update(at=time.monotonic(), result=last)
    return last


def browser_capture(url: str, mode: str, profile: str = "desktop", bad_certificate: bool = False) -> dict:
    """Screenshot + rendered DOM in a fresh, disposable context. Never interacts with the page.

    Call with the FINAL url from http_fetch (already validated hop by hop). Chromium does not pass
    redirect hops through route handlers, so the guard follows redirects itself, checks every hop,
    and fulfils the final response. Only GET/HEAD leave the browser; WebSockets are closed.
    """
    if not config.settings()["planner"].get("use_browser_screenshots", True):
        return {"error": "browser screenshots are switched off in settings"}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"error": "Playwright is not installed"}
    s = config.settings()["network"]
    mobile = profile == "mobile"
    max_hops = int(s.get("max_redirects", 8))

    def guard(route):
        req = route.request
        u = req.url
        if u.startswith(("data:", "blob:")):
            return route.continue_()
        if req.method not in ("GET", "HEAD"):
            return route.abort()
        cur = u
        for _ in range(max_hops + 1):
            if not hop_allowed(cur, mode)[0]:
                return route.abort()
            try:
                resp = route.fetch(url=cur, max_redirects=0)
            except Exception:  # noqa: BLE001
                return route.abort()
            loc = resp.headers.get("location")
            if 300 <= resp.status < 400 and loc:
                cur = urljoin(cur, loc)
                continue
            return route.fulfill(response=resp)
        return route.abort()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=BROWSER_ARGS)
            ctx = browser.new_context(user_agent=s["user_agents"].get(profile), accept_downloads=False,
                                      viewport={"width": 412, "height": 915} if mobile else {"width": 1366, "height": 900},
                                      is_mobile=mobile, java_script_enabled=True, service_workers="block", ignore_https_errors=bad_certificate)
            ctx.route("**/*", guard)
            if hasattr(ctx, "route_web_socket"):
                ctx.route_web_socket("**/*", lambda ws: ws.close())
            page = ctx.new_page()
            page.on("dialog", lambda d: d.dismiss())
            resp = page.goto(url, wait_until="load", timeout=int(s.get("timeout_seconds", 12)) * 1000)
            page.wait_for_timeout(1200)
            shot = page.screenshot(full_page=True, type="png")
            out = {"final_url": page.url, "status": resp.status if resp else None, "html": page.content(),
                   "title": page.title(), "screenshot": shot}
            ctx.close()
            browser.close()
            return out
    except Exception as e:  # noqa: BLE001
        return {"error": f"browser capture failed: {str(e)[:200]}"}


def fetch_bytes(url: str, mode: str, limit: int = 2_000_000) -> bytes | None:
    r = http_fetch(url, mode)
    if r["failure"] or not r["body"]:
        return None
    return r["body"][:limit]


def decode_qr(image_bytes: bytes) -> list[dict]:
    """Decode QR codes passively. A UPI QR carries upi://pay?pa=<payee>&pn=<name>."""
    try:
        import zxingcpp
        from PIL import Image
    except ImportError:
        return [{"error": "QR decoder not installed (pip install zxing-cpp)"}]
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        results = zxingcpp.read_barcodes(img)
    except Exception as e:  # noqa: BLE001
        return [{"error": f"could not decode image: {str(e)[:120]}"}]
    out = []
    for r in results:
        text = r.text
        item = {"text": text[:500]}
        if text.lower().startswith("upi://"):
            q = parse_qs(urlsplit(text).query)
            item.update({"upi": q.get("pa", [""])[0].lower(), "payee_name": q.get("pn", [""])[0], "amount": q.get("am", [""])[0]})
        out.append(item)
    return out


def tls_info(host: str, port: int = 443) -> dict:
    """Certificate issuer/validity/fingerprint for live hosts (live lookups only)."""
    import hashlib
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((host, port), timeout=8) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ss:
                cert = ss.getpeercert()
                der = ss.getpeercert(binary_form=True)
        issuer = dict(x[0] for x in cert.get("issuer", []))
        nb = datetime.strptime(cert["notBefore"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        na = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        san = [v for k, v in cert.get("subjectAltName", []) if k == "DNS"]
        return {"issuer": issuer.get("organizationName") or issuer.get("commonName"), "not_before": nb.isoformat(),
                "not_after": na.isoformat(), "san": san[:20], "fingerprint": hashlib.sha256(der).hexdigest(),
                "self_signed": False, "hostname_mismatch": False}
    except ssl.SSLCertVerificationError as e:
        msg = str(e)
        return {"error": msg[:200], "self_signed": "self signed" in msg or "self-signed" in msg,
                "hostname_mismatch": "mismatch" in msg or "doesn't match" in msg, "expired": "expired" in msg}
    except (ConnectionRefusedError, ConnectionResetError, ssl.SSLError) as e:      # the site answered, but not with TLS
        return {"error": str(e)[:200], "missing": True}
    except Exception as e:  # noqa: BLE001 - no address or no answer says nothing about the certificate
        return {"error": f"{type(e).__name__}: {str(e)[:180]}", "unreachable": True}
