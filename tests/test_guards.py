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


def test_a_notice_states_only_what_an_officer_confirmed(temp_db):
    """Whatever the type, the opening is the same neutral sentence, and automated findings stay out of the document."""
    import json
    from vestige import config, db, notices
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES('http://n.xyz','n.xyz',?)", (db.now(),))
    db.run("INSERT INTO website_complaints VALUES(?, 'C-7')", (wid,))
    flags = [{"id": "D1", "name": "Domain recently registered", "reason": "registered 9 days ago"}, {"id": "D2", "name": "Registration hidden", "reason": "privacy"}]
    pay = {"table": {"Payment Mode": "Crypto", "Gateway Domain": "gate.example", "Payment identifiers": ["x1@ybl"]}, "score": {"flags": []}}
    db.run("INSERT INTO assessments(website_id,ts,current,risk,payment) VALUES(?,?,1,?,?)", (wid, db.now(), json.dumps({"flags": flags}), json.dumps(pay)))
    db.run("INSERT INTO domain_intel(domain,ts,data) VALUES('n.xyz',?,?)", (db.now(), json.dumps({"summary": {"registrar": "Reg-Co", "hosting_org": "Host-Co", "ip": "203.0.113.5"}})))
    db.run("INSERT INTO reviews(target_type,target_id,username,ts,decision,value,remarks,evidence) VALUES('flag',?,'an',?,'confirm',?,'','')",
           (f"{wid}:D1", db.now(), json.dumps({"reason": "registered 6 days ago"})))
    for kind in config.load("categories")["website_types"]:
        if kind["id"] == "benign":
            continue
        db.run("INSERT INTO reviews(target_type,target_id,username,ts,decision,value,remarks,evidence) VALUES('website',?,'an',?,'accept',?,'','')",
               (str(wid), db.now(), json.dumps({"website_type": kind["id"]})))
        ctx = notices._context(wid)
        assert notices.opening(ctx) == (
            f'This notice concerns the URL(s) listed below, reported in complaint(s) C-7. On review, the authorised officer has recorded the following: '
            f'website type "{kind["name"]}"; red flags: Domain recently registered. You are requested, under Section 79(3)(b) of the IT Act, 2000, to remove or disable access to the listed URL(s).')
    assert ctx["tpl"]["header"].startswith("Notice under Section 79(3)(b)") and "pending legal review" in ctx["tpl"]["opening_status"]
    said = json.dumps([notices.opening(ctx), notices._lines(ctx), notices._bullets(ctx)])
    assert "registered 6 days ago" in said and "9 days" not in said                       # as the officer saw it when confirming
    assert not any(x in said for x in ("Registration hidden", "Crypto", "gate.example", "x1@ybl", "Reg-Co", "Host-Co", "203.0.113.5"))
