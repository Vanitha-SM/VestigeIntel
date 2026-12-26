"""Pages that used to be thrown away as failures, alerts that were only noise, and repeated wrong passwords."""
import io
import json
import ssl
import urllib.error

import pytest
from fastapi.testclient import TestClient

from vestige import auth, capture, config, db, monitor, pipeline, planner, risk

BOX = "<form><input name='user'><input type='password' name='password'>{}</form>"


@pytest.mark.parametrize("text", ["Login to continue to your bank account", "Please sign in to continue. Enter the captcha shown below",
                                  "Your SBI account has been suspended. Verify now", "Account suspended. Enter your OTP"])
def test_a_page_with_its_own_password_box_is_evidence_not_a_failure(text):
    assert capture.classify_body(200, f"<p>{text}</p>" + BOX.format("<input name='captcha'>")) is None


def test_a_phishing_line_without_a_form_is_not_a_hosting_suspension():
    assert capture.classify_body(200, "<p>Your net banking account has been suspended. Click the link to restore it.</p>") is None
    assert capture.classify_body(200, "<h1>This account has been suspended</h1><p>Contact your hosting provider.</p>") == "suspended"
    assert capture.classify_body(200, "<h1>Account Suspended</h1>") == "suspended"


def test_real_walls_are_still_failures():
    assert capture.classify_body(200, "<p>You must log in to continue.</p>") == "login"                                  # nothing to enter here
    assert capture.classify_body(200, "<p>Log in to continue</p>" + BOX.format(""), platform=True) == "login"            # Instagram's own box
    assert capture.classify_body(403, "<p>Verify you are human</p>" + BOX.format("")) == "captcha"
    assert capture.classify_body(200, "<p>Checking your browser. Complete the captcha.</p>") == "captcha"
    assert capture.classify_body(200, "<p>This form is protected by reCAPTCHA. " + "We sell sarees and dhotis. " * 50 + "</p>") is None
    assert capture.classify_body(503, "<p>Down</p>") == "unavailable"


class Reply(io.BytesIO):
    status, headers = 200, {"Content-Type": "text/html"}


@pytest.fixture()
def untrusted(monkeypatch):
    """A site whose certificate is refused until the page is read without trusting it."""
    asked = []

    def build(*handlers):
        context = next(h for h in handlers if hasattr(h, "_context"))._context

        class Opener:
            def open(self, req, timeout=None):
                asked.append((req.get_method(), context.verify_mode))
                if context.verify_mode != ssl.CERT_NONE:
                    raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed: self-signed certificate"))
                return Reply(b"<title>SBI</title><p>State Bank of India. Login to continue</p>" + BOX.format("").encode())
        return Opener()
    monkeypatch.setattr(capture.urllib.request, "build_opener", build)
    monkeypatch.setattr(capture, "hop_allowed", lambda url, mode: (True, None, "203.0.113.7"))
    return asked


def test_a_page_behind_an_untrusted_certificate_is_read_and_the_problem_recorded(untrusted):
    r = capture.http_fetch("https://sbi-kyc.top/", "live")
    assert r["failure"] is None and b"State Bank" in r["body"] and r["chain"] == [{"url": "https://sbi-kyc.top/", "status": 200, "certificate": "self-signed"}]
    assert [m for m, _ in untrusted] == ["GET", "GET"] and untrusted[0][1] == ssl.CERT_REQUIRED                          # trusted first, always


def test_other_failures_are_not_retried_without_checking(monkeypatch):
    tried = []

    class Opener:
        def open(self, req, timeout=None):
            tried.append(1)
            raise urllib.error.URLError(ConnectionRefusedError("refused"))
    monkeypatch.setattr(capture.urllib.request, "build_opener", lambda *a: Opener())
    monkeypatch.setattr(capture, "hop_allowed", lambda url, mode: (True, None, "203.0.113.7"))
    assert capture.http_fetch("https://x.top/", "live")["failure"] == "unavailable" and len(tried) == 1


def test_the_certificate_problem_reaches_the_evidence_and_the_score(temp_db, untrusted, monkeypatch):
    s = json.loads(json.dumps(config.settings()))
    s["planner"].update(use_browser_screenshots=False, enable_second_profile=False)
    monkeypatch.setattr(config, "settings", lambda: s)
    monkeypatch.setattr(capture, "resolve_target", lambda url: (url, "live", None))
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES('https://sbi-kyc.top/','sbi-kyc.top',?)", (db.now(),))
    res = pipeline.analyse_website(wid)
    cap = db.one("SELECT * FROM captures WHERE website_id=? AND profile='desktop'", (wid,))
    assert cap["failure_reason"] is None and cap["html_sha256"] and "self-signed" in cap["planner_log"]
    flag = next(f for f in res["risk"]["flags"] if f["id"] == "D8")
    assert "self-signed" in flag["reason"] and res["risk"]["level"] in ("High", "Critical")


def text_change(before, after, contacts=("a@x.in", "a@x.in")):
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES(?,'m.top',?)", (f"https://m.top/{db.one('SELECT COUNT(*) n FROM websites')['n']}", db.now()))

    def capture_now(text, mail):
        db.run("INSERT INTO captures(website_id,ts,profile,text_excerpt,elements,status_code) VALUES(?,?,'desktop',?,?,200)", (wid, db.now(), text, json.dumps({"contacts": {"email": [mail]}})))
    capture_now(before, contacts[0])
    pipeline.analyse_website, real = lambda w, u: capture_now(after, contacts[1]), pipeline.analyse_website
    try:
        return {a["kind"] for a in monitor.check(wid)}
    finally:
        pipeline.analyse_website = real


def test_a_clock_on_the_page_is_not_an_alert_but_new_wording_or_contacts_are(temp_db):
    page = "Buy fresh flowers in Madurai today. We deliver to every street before noon and take orders by phone. Visitors online: {} Time: {}"
    assert text_change(page.format(41, "10:05"), page.format(77, "18:40")) == set()
    assert text_change(page.format(41, "10:05"), "Your bank account is blocked. Enter your card number and OTP to restore it.") == {"content"}
    assert text_change(page.format(41, "10:05"), page.format(41, "10:05"), ("a@x.in", "b@y.in")) == {"contacts"}


def test_repeated_wrong_passwords_are_refused_for_a_while(temp_db, monkeypatch):
    from vestige.api import app
    db.conn()
    auth.create_user("an", "analyst", "analyst-pass-1")
    auth.create_user("off", "authorised_officer", "officer-pass-1")
    c = TestClient(app)

    def sign_in(name, pw):
        return c.post("/api/login", json={"username": name, "password": pw}).status_code
    assert [sign_in("an", "wrong") for _ in range(4)] == [401] * 4 and sign_in("an", "analyst-pass-1") == 200                # a success starts the count again
    assert [sign_in("an", "wrong") for _ in range(6)] == [401] * 5 + [429]
    assert sign_in("an", "analyst-pass-1") == 429 and sign_in("off", "officer-pass-1") == 200                                # only that name
    assert [sign_in("nobody", "x") for _ in range(6)][-1] == 429                                                             # says nothing about who exists
    s = json.loads(json.dumps(config.settings()))
    s["app"]["lock_minutes"] = 0
    monkeypatch.setattr(config, "settings", lambda: s)
    assert sign_in("an", "analyst-pass-1") == 200                                                                           # and it ends by itself
