from vestige import risk, rules
from vestige.lookalike import brand_match, compare


def test_unassessed_rules_are_excluded_not_counted_clean():
    facts = {"page.available": True, "page.credential_form": True, "blacklist.status": None, "domain.age_days": None}
    res = risk.score(facts)
    assert any(f["id"] == "C7" for f in res["flags"])
    assert any(u["id"] == "D1" for u in res["not_assessed"])
    assert res["groups"]["domain"]["percent"] is None


def test_floor_applies_for_blacklist_but_not_for_whitelisted_domains():
    # a blacklisted domain whose page shows no content red flags would average low; the floor lifts it
    bl = risk.score({"blacklist.status": "Confirmed Blacklisted", "blacklist.source": "x", "page.available": True})
    assert bl["percent"] == 75 and bl["floors"][0]["id"] == "F1"
    benign = risk.score({"intel.prior_complaints": 9, "intel.register_status": "Whitelisted or Benign"})
    assert not benign["floors"]


def test_officer_dismissed_flag_is_removed_from_score():
    facts = {"page.available": True, "page.credential_form": True, "page.sensitive_fields": "OTP"}
    full = risk.score(facts)
    dismissed = risk.score(facts, {"C7"})
    assert dismissed["percent"] < full["percent"]
    assert [f["id"] for f in dismissed["dismissed"]] == ["C7"]


def test_rule_conditions():
    assert rules.evaluate({"all": [{"fact": "a", "op": "lt", "value": 3}, {"not": {"fact": "b", "op": "truthy"}}]}, {"a": 1, "b": 0})
    assert not rules.evaluate({"fact": "a", "op": "gte", "value": 3}, {"a": None})


def test_lookalike_methods():
    assert compare("quickprofit-trade.top", "quickprofit-trade.xyz").startswith("TLD variation")
    assert compare("sbl-kyc-update.co", "sbi-kyc-update.co") is not None
    assert brand_match("amazon-festive-deals.shop")["brand"] == "amazon"
    assert brand_match("amazon.in") is None
