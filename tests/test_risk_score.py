"""The risk score follows the red flags that were found, and an unread page is never called low risk."""
import copy

import pytest
import yaml

from vestige import config, db, export, page, payments, pipeline, risk

PHISH = ("<html><head><title>State Bank of India - Login</title></head><body><h1>Welcome to State Bank of India</h1><form><input name='username'>"
         "<input type='password' name='password'><input name='otp'><input name='cardnumber'><input name='cvv'></form></body></html>")
SHOP = ("<html><head><title>Kaveri Handlooms store</title></head><body><h1>Handloom sarees</h1><p>We take net banking. 10% off with HDFC Bank cards.</p>"
        "<form action='/login'><input name='email'><input type='password' name='password'></form><script src='https://checkout.razorpay.com/v1/checkout.js'></script></body></html>")


def facts(html, domain, age=None, complaints=1):
    a = page.analyze(html, f"https://{domain}/") if html else None
    pay = payments.analyse(a, domain, [], [], [], (a or {}).get("posing_as") or (a or {}).get("title"))["facts"]
    f = risk.build_facts({"id": 1, "domain": domain}, None, a, {"summary": {"age_days": age}}, {}, {}, pay, None, None, {}, [], {})
    return {**f, "intel.prior_complaints": complaints, "intel.register_status": "Newly Identified"}


def test_a_new_phishing_page_is_critical_without_any_fixed_minimum(temp_db):
    s = risk.score(facts(PHISH, "secure-netlogin.top", 4))                       # the name resembles no brand, so no minimum helps
    assert s["level"] == "Critical" and not s["floors"]


def test_an_area_with_nothing_in_it_never_lowers_the_score(temp_db):
    f = facts(PHISH, "secure-netlogin.top")
    without = risk.score({k: v for k, v in f.items() if not k.startswith("payment.")})
    clean = risk.score({**{k: v for k, v in f.items() if not k.startswith("payment.")}, "payment.evaluated": True})
    assert clean["percent"] == without["percent"] and clean["applicable_criteria"] > without["applicable_criteria"]


def test_flags_applicable_criteria_score_and_percentage_are_separate(temp_db):
    s = risk.score(facts(PHISH, "secure-netlogin.top", 4))
    assert s["red_flags"] < s["applicable_criteria"] and 0 < s["flag_percent"] < s["percent"] <= 100


def test_an_honest_shop_that_mentions_a_bank_stays_low(temp_db):
    s = risk.score(facts(SHOP, "kaveri-handlooms.in", 2600))
    assert s["level"] == "Low" and not {"C2", "C7"} & {x["id"] for x in s["flags"]}


def test_official_sites_are_not_posing_as_themselves(temp_db):
    for domain in ("canarabank.com", "netbanking.canara.bank.in", "district.tn.gov.in"):
        assert not {"C2", "C7"} & {x["id"] for x in risk.score(facts(PHISH, domain, 6000))["flags"]}
    assert "C2" in {x["id"] for x in risk.score(facts(PHISH, "tn-gov.in", 6000))["flags"]}      # looks like the ending, but is not it


def test_complaints_alone_ask_for_a_check_and_with_a_sign_on_the_site_make_it_high(temp_db):
    plain = "<html><title>Old Marketplace</title><body>Buy and sell used goods near you.</body></html>"
    old = risk.score(facts(plain, "old-marketplace.in", 14 * 365, complaints=3))
    assert old["level"] == "Medium" and old["action"] == "Verify"
    assert risk.score(facts(plain, "new-marketplace.in", 20, complaints=3))["level"] == "High"


def test_a_page_that_was_never_read_is_not_assessed(temp_db):
    s = risk.score(facts(None, "never-seen.xyz"))
    assert s["level"] == "Not assessed" and s["percent"] is None and "Capture" in s["action"]
    unread = payments.score({"payment.evaluated": None})
    assert unread["percent"] is None and unread["level"] == "Not assessed"
    listed = risk.score({**facts(None, "never-seen.xyz"), "blacklist.status": "Confirmed Blacklisted"})
    assert listed["level"] == "Critical"                                          # what is known still counts
    order = sorted([{"Risk Level": x, "Risk Score": None, "website_id": 1} for x in ("Low", "Not assessed", "Critical", "Medium")], key=export.queue_order)
    assert [r["Risk Level"] for r in order] == ["Critical", "Medium", "Not assessed", "Low"]


def capture(wid, name, html=None, failure=None):
    path = config.data_dir() / name
    if html:
        path.write_text(html, encoding="utf-8")
    db.run("INSERT INTO captures(website_id,ts,mode,profile,requested_url,final_url,failure_reason,html_path) VALUES(?,?,'live','desktop','https://p.top/','https://p.top/',?,?)",
           (wid, db.now(), failure, config.rel_data(path) if html else None))


def test_a_block_page_is_not_judged_and_an_earlier_copy_is_used(temp_db):
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES('https://p.top/','p.top',?)", (db.now(),))
    capture(wid, "block.html", "<html><title>Attention</title><body>Verify you are human</body></html>", "CAPTCHA/bot protection")
    first = pipeline.assess(wid)["risk"]
    assert first["level"] == "Not assessed" and first["last_check"]["copy_from"] is None
    capture(wid, "real.html", PHISH)
    seen = pipeline.assess(wid)["risk"]
    assert seen["level"] in ("High", "Critical") and "last_check" not in seen
    capture(wid, "gone.html", failure="DNS resolution failure")                   # taken down: the evidence is still what it was
    later = pipeline.assess(wid)["risk"]
    assert later["percent"] == seen["percent"] and later["last_check"]["problem"] == "DNS resolution failure" and later["last_check"]["copy_from"]


def test_payment_words_are_whole_words(temp_db):
    def modes(text):
        return payments.analyse(page.analyze(f"<p>{text}</p>", "https://x.in/"), "x.in", [], [], [], "x")["modes"]
    assert modes("It is advisable to visit the visage salon") == [] and modes("We take Visa and RuPay") == ["Card"]
    assert not page.analyze("<p>A glimpse of shrimps</p>", "https://x.in/")["payment_page"]


def test_gateway_indicator_says_yes_only_for_a_blacklisted_payment_site(temp_db):
    from vestige import register
    html = "<p>Pay now</p><form action='https://odd-pay.top/x'><input name='amount'></form>"
    def shown():
        return payments.analyse(page.analyze(html, "https://x.in/"), "x.in", [], [], [], "x")["table"]["Illegal/Unauthorised Gateway Indicator"]
    assert shown() == "Requires Verification"
    register.add_blacklist("odd-pay.top", "domain", "I4C list", "2026-12-01", "fraud", 1.0, "Confirmed Blacklisted")
    assert shown() == "Yes"


@pytest.mark.parametrize("change", [lambda c: c.pop("low_needs"), lambda c: c["groups"].update(content=0.3), lambda c: c["groups"]["content"].update(full=0), lambda c: c["groups"]["content"].update(most=1.5)])
def test_wrong_scoring_settings_are_refused(change):
    cfg = copy.deepcopy(yaml.safe_load((config.ROOT / "config" / "scoring.yaml").read_text(encoding="utf-8")))
    config.validate("scoring", cfg)
    change(cfg)
    with pytest.raises(ValueError):
        config.validate("scoring", cfg)
