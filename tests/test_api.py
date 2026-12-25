"""API-level checks of the human-in-the-loop gates (no website capture needed)."""
import json

from fastapi.testclient import TestClient


def _client(temp_db):
    from vestige import auth, db
    from vestige.api import app
    db.conn()
    auth.create_user("an", "analyst", "analyst-pass-1")
    auth.create_user("off", "authorised_officer", "officer-pass-1")
    auth.create_user("adm", "admin", "admin-pass-1")
    return TestClient(app)


def _login(c, u, p):
    assert c.post("/api/login", json={"username": u, "password": p}).status_code == 200


def test_ingest_masks_complainant_and_extracts_indicators(temp_db):
    c = _client(temp_db)
    _login(c, "an", "analyst-pass-1")
    csv = ("Title row\nAcknowledgement No,Crime Additional Information,Complainant Mobile,Suspect UPI\n"
           "C-1,They called from 9840012345 and I paid,9876543210,fraud1@ybl\n")
    from vestige import ingest, pipeline
    res = ingest.ingest("t.csv", csv.encode(), "an")
    assert res["imported"] == ["C-1"]
    pipeline.process_complaint("C-1")
    d = c.get("/api/complaints/C-1").json()
    assert d["complainant"]["mobile"].endswith("•••")
    assert {i["normalized"] for i in d["indicators"] if i["role"] == "suspect"} >= {"+919840012345", "fraud1@ybl"}


def test_notice_requires_verification_and_four_eyes(temp_db):
    c = _client(temp_db)
    from vestige import db
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES('http://bad.xyz','bad.xyz',?)", (db.now(),))
    db.run("INSERT INTO assessments(website_id,ts,facts,risk,payment,classification,current) VALUES(?,?,?,?,?,?,1)",
           (wid, db.now(), "{}", json.dumps({"flags": [], "level": "High", "percent": 60}), "{}", json.dumps({"website_type": "phishing", "fraud_type": "kyc_banking"})))
    _login(c, "an", "analyst-pass-1")
    assert c.post(f"/api/websites/{wid}/notice").status_code == 409
    assert c.post(f"/api/websites/{wid}/review", json={"decision": "accept", "remarks": "checked"}).status_code == 200
    n = c.post(f"/api/websites/{wid}/notice")
    assert n.status_code == 200
    nid = n.json()["id"]
    assert c.post(f"/api/notices/{nid}/decision", json={"decision": "approved"}).status_code == 403  # analyst lacks permission
    _login(c, "off", "officer-pass-1")
    assert c.post(f"/api/notices/{nid}/decision", json={"decision": "approved"}).json()["status"].startswith("approved")


def test_admin_cannot_view_evidence_and_audit_chain_verifies(temp_db):
    c = _client(temp_db)
    _login(c, "adm", "admin-pass-1")
    assert c.get("/api/evidence/verify").status_code == 403
    assert c.get("/api/audit").json()["verify"]["ok"] is True
