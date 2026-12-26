"""One end-to-end run of the demo data, checked against items (a) to (p) of the requirement document.

Page screenshots are switched off here to keep the run fast; tests/test_browser_status.py covers the browser itself.
"""
import io
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    d = tmp_path_factory.mktemp("run")
    mp.setenv("VESTIGE_DB", str(d / "t.db"))
    mp.setenv("VESTIGE_DATA_DIR", str(d))
    from mock_sites import server
    from vestige import auth, config, db, ingest, pipeline, register
    from vestige.api import app as api
    httpd = server.serve(0)
    s = json.loads(json.dumps(config.settings()))
    s["demo_hosts"]["base_url"] = f"http://127.0.0.1:{httpd.server_port}"
    s["planner"]["use_browser_screenshots"] = False
    mp.setattr(config, "settings", lambda: s)
    db.conn()
    auth.create_user("an", "analyst", "analyst-pass-1")
    auth.create_user("off", "authorised_officer", "officer-pass-1")
    c = TestClient(api)
    c.post("/api/login", json={"username": "an", "password": "analyst-pass-1"})
    register.seed_from_file(config.ROOT / "sample_data" / "intel_seed.json")
    res = ingest.ingest("ncrp_sample.xlsx", (config.ROOT / "sample_data" / "ncrp_sample.xlsx").read_bytes(), "an")
    pipeline.full_run(None, res["imported"], "an")
    c.ingested = res
    yield c
    server.changed = False
    httpd.shutdown()
    mp.undo()


def site(c, domain):
    wid = next(w["website_id"] for w in c.get("/api/websites").json() if w["Domain"] == domain)
    return wid, c.get(f"/api/websites/{wid}").json()


def test_a_reads_the_daily_file(app):
    assert len(app.ingested["imported"]) == 73 and {"narrative", "suspect_upi"} <= set(app.ingested["column_map"])


def test_b_accounts_on_platforms_are_told_apart():
    from vestige.extract import Extractor
    got = lambda t: [(i.type, i.normalized) for i in Extractor().extract(t)]  # noqa: E731
    assert got("https://www.facebook.com/profile.php?id=111") != got("https://www.facebook.com/profile.php?id=222")
    assert got("https://t.me/s/quick_vip") == got("https://t.me/quick_vip/45") == got("t.me/quick_vip") == [("telegram", "quick_vip")]
    assert got("https://www.instagram.com/reel/Cabc1/")[0][0] == "url"          # a post does not name the account
    assert got("chat.whatsapp.com/AbCdEf123") == [("whatsapp", "https://chat.whatsapp.com/AbCdEf123")]
    assert got("linkedin.com/in/fakehr")[0][0] == "url"


def test_c_status_and_repeats(app):
    assert site(app, "neithal-kyc-update.co")[1]["classification"]["register_status"] == "Blacklisted"
    look = site(app, "quickprofit-trade.top")[1]["classification"]["lookalike"]["known_variants"]
    assert any(v["domain"] == "quickprofit-trade.in" and "TLD" in v["method"] for v in look)
    repeats = [i for c in app.get("/api/complaints").json()[:20] for i in app.get(f"/api/complaints/{c['complaint_id']}").json()["indicators"] if i["also_in"]]
    assert repeats and all(i["role"] != "complainant" for i in repeats)


def test_d_websites_profiles_and_failures_are_recorded(app):
    _, d = site(app, "tarang.example/quickprofit_vip")
    cap = d["captures"][0]
    assert cap["final_url"] == "https://tarang.example/quickprofit_vip" and cap["html_sha256"] and cap["title"].startswith("QuickProfit VIP")
    assert "qpdesk77@ybl" in cap["elements"]["contacts"]["upi"]
    assert d["classification"]["website_type"] == "fake_investment" and d["risk"]["groups"]["domain"]["flags"] == 0
    assert site(app, "secure-verify.site")[1]["captures"][0]["failure_reason"] == "CAPTCHA/bot protection"
    assert site(app, "mega-offer-expired.in")[1]["captures"][0]["failure_reason"] == "Domain expired"
    assert len(site(app, "citizen-refund-cell.in")[1]["captures"][-1]["redirect_chain"]) == 2


def test_d_short_links_are_opened_but_platform_home_pages_are_not():
    from vestige import config
    from vestige.extract import Extractor, page_target
    to = lambda t: [x for i in Extractor().extract(t) if (x := page_target(i, config.known()))]  # noqa: E731
    assert to("link https://bit.ly/3AbC") == [("https://bit.ly/3AbC", "bit.ly/3abc")]
    assert to("Telegram channel @quick_vip") == [("https://t.me/quick_vip", "t.me/quick_vip")]
    assert to("https://t.me/+AbCdEf12") == [("https://t.me/+AbCdEf12", "t.me/+abcdef12")]
    assert to("https://www.google.com/search?q=x") == [] and to("https://facebook.com") == []


def test_e_f_domain_intelligence_and_blacklist_source(app):
    _, d = site(app, "neithal-kyc-update.co")
    s, bl = d["intel"]["summary"], d["classification"]["blacklist"]
    assert d["intel"]["_source"] == "fixture" and all(s[k] for k in ("registrar", "created", "ip", "asn", "tls_issuer", "nameservers"))
    assert bl["status"] == "Confirmed Blacklisted" and all(bl[k] for k in ("source", "listed_at", "reason", "confidence"))


def test_g_h_payment_findings_need_a_person(app):
    wid, d = site(app, "quickprofit-trade.xyz")
    assert {"UPI", "UPI QR", "Crypto"} <= set(d["payment"]["table"]["Payment Mode"].split(", "))
    assert d["payment"]["verification"] == "Pending"
    flags = [f["id"] for f in d["payment"]["score"]["flags"]]
    assert "PF1" in flags and app.post(f"/api/websites/{wid}/flags/NOPE", json={"decision": "confirm"}).status_code == 404
    before = d["payment"]["score"]["percent"]
    for f in flags:
        assert app.post(f"/api/websites/{wid}/flags/{f}", json={"decision": "dismiss" if f == "PF1" else "confirm"}).status_code == 200
    d = app.get(f"/api/websites/{wid}").json()
    assert d["payment"]["verification"] == "Confirmed" and d["payment"]["score"]["percent"] < before
    assert "P1" in [f["id"] for f in d["risk"]["dismissed"]]                     # the same finding in the risk profile


def test_i_j_risk_profile_explains_itself(app):
    r = site(app, "neithal-kyc-update.co")[1]["risk"]
    assert r["level"] == "Critical" and r["red_flags"] <= r["applicable_criteria"] and all(f["reason"] for f in r["flags"])


def test_i_redirect_to_another_domain_is_seen():
    from vestige import risk
    cap = {"requested_url": "https://a-shop.in/x", "final_url": "https://evil-pay.top/y", "mode": "live", "redirect_chain": "[]"}
    facts = risk.build_facts({"id": 1, "domain": "a-shop.in"}, cap, None, {}, {}, {}, {}, None, None, {}, [], {})
    assert facts["page.cross_domain_redirect"] is True and "a-shop.in → evil-pay.top" in facts["page.redirect_summary"]


def test_k_suggestion_lists_every_input_and_uses_verified_sites(app):
    _, d = site(app, "quickprofit-trade.top")
    assert {"Complaint narrative", "Domain age", "Blacklists and threat feeds", "Shared infrastructure"} <= {x["input"] for x in d["classification"]["considered"]}
    # a portal named in unrelated complaints is not typed from what those complaints say
    assert site(app, "shared-info-portal.in")[1]["classification"]["website_type"] not in ("fake_loan", "fake_bank")
    from vestige import risk
    empty = {"percent": 40}
    assert risk.recommend_type("", None, "x1.top", {"kit.verified_types": {"old.xyz": "fake_job"}}, empty, None)["website_type"] == "fake_job"
    assert risk.recommend_type("", None, "x1.top", {}, empty, None)["website_type"] == "undetermined"


def test_k_keywords_match_whole_word_starts():
    from vestige.text import classify
    assert classify("premium plan")["matched"] == [] and "loan" in classify("loanukku apply panninen")["matched"]


def test_m_infrastructure_clusters(app):
    cs = app.get("/api/infrastructure").json()
    assert any({"quickprofit-trade.xyz", "quickprofit-trade.top"} <= set(c["domains"]) for c in cs) and all(s["domains"] for c in cs for s in c["shared"])
    assert app.get("/api/domain/tarang.example/quickprofit_vip").json()["status"]["complaints"]


def test_l_n_o_verified_decision_reaches_the_notice(app):
    from docx import Document
    wid, d = site(app, "neithai-kyc-update.co")
    assert app.post(f"/api/websites/{wid}/notice").status_code == 409
    flags = [f["id"] for f in d["risk"]["flags"]]
    app.post(f"/api/websites/{wid}/flags/{flags[0]}", json={"decision": "confirm"})
    app.post(f"/api/websites/{wid}/review", json={"decision": "modify", "website_type": "phishing", "fraud_type": "kyc_banking",
                                                "remarks": "Checked against bank list", "evidence": "Case diary 14"})
    nid = app.post(f"/api/websites/{wid}/notice").json()["id"]
    doc = Document(io.BytesIO(app.get(f"/api/notices/{nid}/docx").content))
    text = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    assert "Phishing website (verified by an" in text and "Case diary 14" in text and "Checked against bank list" in text
    listed = [f for f in d["risk"]["flags"] if f["name"] + ":" in text]
    assert [f["id"] for f in listed] == flags[:1]                                 # unconfirmed flags are not presented as verified
    assert app.get(f"/api/notices/{nid}/pdf").content[:4] == b"%PDF"
    ids = ", ".join(d["complaints"]) if isinstance(d["complaints"][0], str) else ", ".join(c["complaint_id"] for c in d["complaints"])
    opening = (f'This notice concerns the URL(s) listed below, reported in complaint(s) {ids}. On review, the authorised officer has recorded the '
               f'following: website type "Phishing website"; red flags: {listed[0]["name"]}. '
               "You are requested, under Section 79(3)(b) of the IT Act, 2000, to remove or disable access to the listed URL(s).")
    assert opening in [p.text for p in doc.paragraphs] and "Draft wording, pending legal review." in text


def test_o_a_profile_can_get_a_notice(app):
    wid, _ = site(app, "tarang.example/quickprofit_vip")
    app.post(f"/api/websites/{wid}/review", json={"decision": "accept"})
    assert app.post(f"/api/websites/{wid}/notice").status_code == 200
    from vestige import db
    assert db.one("SELECT 1 FROM register WHERE value='tarang.example/quickprofit_vip'") and not db.one("SELECT 1 FROM register WHERE value='tarang.example'")


def test_p_monitoring_finds_a_change(app):
    from vestige import monitor
    wid, _ = site(app, "quickprofit-trade.xyz")
    assert monitor.check(wid) == []
    assert app.post("/api/demo/change").json()["changed"] is True
    kinds = {a["kind"] for a in monitor.check(wid)}
    assert {"payment_identifiers", "ip", "certificate"} <= kinds
    assert {a["kind"] for a in app.get("/api/alerts").json()} >= kinds
    app.post("/api/demo/change")


def test_consolidated_record_has_every_field_of_section_c(app):
    need = ["Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source", "Domain Age", "Hosting/IP",
            "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator", "Payment Red Flags", "Website Red Flags",
            "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available", "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time"]
    ws = load_workbook(io.BytesIO(app.get("/api/export/records.xlsx").content))["Consolidated records"]
    assert set(need) <= {c.value for c in ws[1]}
    row = next(r for r in app.get("/api/records").json() if r["Domain"] == "neithai-kyc-update.co")
    assert row["Website Type"] == "Fake banking/financial website" and row["Verified Website Type"] == "Phishing website"
    reported = next(r for r in app.get("/api/records").json() if r["Domain"] == "parttime-taskhub.site")
    assert reported["Blacklist Status"] == "Yes (Reported)"


def test_export_text_cannot_run_as_a_formula():
    from vestige import export
    out = export.to_csv([{"Reviewer Remarks": "=HYPERLINK(1)", "URL": "http://a.in"}]).decode("utf-8-sig")
    assert "'=HYPERLINK(1)" in out
