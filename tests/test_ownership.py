"""Whose detail is it: an officer's confirmation decides what may link complaints or appear in a notice."""
import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def desk(temp_db, monkeypatch):
    from vestige import auth, config, db, pipeline
    from vestige.api import app
    settings = json.loads(json.dumps(config.settings()))
    settings["ownership"] = {"confirmation": "none"}                    # each test chooses its own setting
    monkeypatch.setattr(config, "settings", lambda: settings)
    db.conn()
    auth.create_user("an", "analyst", "analyst-pass-1")
    for n in range(3):
        db.run("INSERT INTO complaints(complaint_id,narrative,complainant,suspect,category_reported,created_at) VALUES(?,?,?,?,?,?)",
               (f"C{n}", f"They called me from 9840012345 and I paid to fraud77@ybl. Case {n}.", "{}", "{}", "", db.now()))
        pipeline.process_complaint(f"C{n}")
    c = TestClient(app)
    c.post("/api/login", json={"username": "an", "password": "analyst-pass-1"})
    c.mode = lambda m: settings.update(ownership={"confirmation": m})
    return c


def _links():
    from vestige import pipeline
    return {i.id: {x[1] for x in i.identifiers} for i in pipeline.linking_items()[0]}


def test_the_shipped_default_needs_confirmation_for_peoples_details():
    from vestige import ownership
    assert ownership.mode() == "people"
    assert ownership.needs_confirmation("phone") and ownership.needs_confirmation("upi") and not ownership.needs_confirmation("domain")


def test_unconfirmed_details_do_not_link_when_confirmation_is_required(desk):
    from vestige import pipeline
    assert all("fraud77@ybl" in v for v in _links().values())            # "none": suggestions are used
    desk.mode("people")
    assert not any(_links().values()) and pipeline.recompute_campaigns()["stats"]["campaigns"] == 0
    assert desk.get("/api/ownership").json()["shared"] == 2
    r = desk.post("/api/ownership", json={"type": "upi", "value": "fraud77@ybl", "role": "suspect"}).json()
    assert r == {"complaints": 3, "campaigns": 1}
    assert all(v == {"fraud77@ybl"} for v in _links().values())


def test_decisions_survive_processing_again_and_can_differ_by_complaint(desk):
    from vestige import db, pipeline
    desk.mode("people")
    desk.post("/api/ownership", json={"type": "phone", "value": "+919840012345", "role": "suspect", "complaint_ids": ["C0", "C1"]})
    desk.post("/api/ownership", json={"type": "phone", "value": "+919840012345", "role": "complainant", "complaint_ids": ["C2"]})
    for n in range(3):
        pipeline.process_complaint(f"C{n}")
    assert _links() == {"C0": {"+919840012345"}, "C1": {"+919840012345"}, "C2": set()}
    assert db.one("SELECT COUNT(*) n FROM ownership")["n"] == 3
    assert db.one("SELECT COUNT(*) n FROM audit WHERE action='confirm_owner'")["n"] == 2


def test_a_real_helpline_is_neither_sides_and_never_links(desk):
    from vestige import pipeline
    assert desk.post("/api/ownership", json={"type": "phone", "value": "+919840012345", "role": "reference"}).status_code == 200
    pipeline.process_complaint("C0")
    assert all("+919840012345" not in v for v in _links().values())
    assert all(i["value"] != "+919840012345" for i in desk.get("/api/ownership").json()["items"])


def test_a_wrong_extraction_stays_removed_after_processing_again(desk):
    from vestige import db, pipeline
    i = db.one("SELECT id FROM indicators WHERE complaint_id='C0' AND type='upi'")["id"]
    desk.post(f"/api/indicators/{i}", json={"verified": False})
    pipeline.process_complaint("C0")
    assert "fraud77@ybl" not in _links()["C0"] and "fraud77@ybl" in _links()["C1"]


def test_domains_need_confirmation_only_when_every_detail_does(desk):
    from vestige import ownership
    row = [{"complaint_id": "C0", "type": "domain", "normalized": "bad.xyz"}]
    desk.mode("people")
    assert ownership.usable(row) == row
    desk.mode("all")
    assert ownership.usable(row) == []


def test_notices_withhold_unconfirmed_and_victim_identifiers(desk):
    from vestige import db, ownership
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES('http://bad.xyz','bad.xyz',?)", (db.now(),))
    db.run("INSERT INTO website_complaints VALUES(?, 'C0')", (wid,))
    shown = ["fraud77@ybl", "other@ybl"]
    assert ownership.for_notice(wid, shown) == ([], shown)                             # even where linking does not wait for an officer
    desk.mode("people")
    assert ownership.for_notice(wid, shown) == ([], shown)
    desk.post("/api/ownership", json={"type": "page", "value": "other@ybl", "role": "suspect", "website_id": wid})
    assert ownership.for_notice(wid, shown) == (["other@ybl"], ["fraud77@ybl"])
    desk.post("/api/ownership", json={"type": "upi", "value": "fraud77@ybl", "role": "complainant"})
    desk.mode("none")
    assert ownership.for_notice(wid, shown) == (["other@ybl"], ["fraud77@ybl"])       # a victim's own ID never goes out


def test_bad_requests_and_settings_are_refused(desk):
    from vestige import config
    assert desk.post("/api/ownership", json={"type": "upi", "value": "x@ybl", "role": "suspect"}).status_code == 404
    assert desk.post("/api/ownership", json={"type": "upi", "value": "fraud77@ybl", "role": "bank"}).status_code == 400
    with pytest.raises(ValueError, match="ownership"):
        config.validate("settings", {**config.settings(), "ownership": {"confirmation": "maybe"}})
