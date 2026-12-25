"""Guards found in code review: capture policy, config validation, notice decisions."""
import json

import pytest

from vestige import capture, config


def test_demo_mode_allows_only_the_replica_origin(monkeypatch):
    base = config.settings()["demo_hosts"]["base_url"].rstrip("/")
    assert capture.hop_allowed(base + "/quickprofit/", "demo_replica")[0]
    # other loopback ports (e.g. a local LLM) and external hosts fall back to the live policy (off by default)
    assert capture.hop_allowed("http://127.0.0.1:11434/api/tags", "demo_replica") == (False, "policy", None)
    assert capture.hop_allowed("http://example.com/", "demo_replica")[0] is False


def test_live_policy_blocks_non_global_addresses(monkeypatch):
    s = json.loads(json.dumps(config.settings()))
    s["network"]["allow_external_capture"] = True
    monkeypatch.setattr(config, "settings", lambda: s)
    for host in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "100.64.0.5"):
        ok, key, _ = capture.hop_allowed(f"http://{host}/", "live")
        assert not ok and key == "blocked_target", host
    assert capture.hop_allowed("file:///etc/passwd", "live")[0] is False


def test_config_validation_rejects_breaking_edits():
    settings = config.load("settings")
    no_roles = {k: v for k, v in settings.items() if k != "roles"}
    with pytest.raises(ValueError, match="roles"):
        config.validate("settings", no_roles)
    bad_demo = json.loads(json.dumps(settings))
    bad_demo["demo_hosts"]["base_url"] = "http://10.0.0.5:80"
    with pytest.raises(ValueError, match="loopback"):
        config.validate("settings", bad_demo)
    scoring = json.loads(json.dumps(config.load("scoring")))
    scoring["rules"][0]["when"] = {"fact": "domain.age_days", "op": "younger_than", "value": 3}
    with pytest.raises(ValueError, match="unknown operator"):
        config.validate("scoring", scoring)


def test_notice_can_only_be_decided_once_and_needs_current_verification(temp_db):
    from vestige import db, notices
    db.conn()
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES('http://bad.xyz','bad.xyz',?)", (db.now(),))
    db.run("INSERT INTO assessments(website_id,ts,facts,risk,payment,classification,current) VALUES(?,?,?,?,?,?,1)",
           (wid, db.now(), "{}", json.dumps({"flags": []}), "{}", json.dumps({"website_type": "phishing"})))
    review = "INSERT INTO reviews(target_type,target_id,username,ts,decision,value,remarks,evidence) VALUES('website',?,?,?,?,?,'','')"
    db.run(review, (str(wid), "an", db.now(), "accept", json.dumps({"website_type": "phishing"})))
    first = notices.generate(wid, "an")["id"]
    second = notices.generate(wid, "an")["id"]
    assert notices.decide(first, "approved", "off")["status"].startswith("approved")
    with pytest.raises(ValueError, match="already decided"):
        notices.decide(first, "rejected", "off")
    db.run(review, (str(wid), "off", db.now(), "benign", json.dumps({"website_type": "benign"})))
    with pytest.raises(ValueError, match="cannot approve"):
        notices.decide(second, "approved", "off")
