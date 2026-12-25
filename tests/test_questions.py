"""Officer questions: previews must match what really happens, and wording alone must never merge."""
import pytest

from vestige import config
from vestige.linking import Item, Linker, Overrides
from vestige.questions import apply_answer
from vestige.synth import generate

INVEST = "They added me to a VIP stock group promising guaranteed daily profit and asked me to invest more to unlock withdrawal"
COURIER = "Parcel held at customs with illegal items, the officer on video call threatened arrest and asked for verification money"
RENT = "House owner said he is in the army and asked advance for the flat, after paying he stopped responding"


def groups(out):
    return sorted(c["members"] for c in out["campaigns"])


def shared_phone_items():
    return [Item("a1", INVEST, "investment", [("upi", "op@ybl"), ("phone", "+919000000001")]),
            Item("a2", INVEST, "investment", [("upi", "op@ybl")]),
            Item("d1", COURIER, "courier", [("phone", "+919000000001")]),
            Item("d2", RENT, "rental", [("phone", "+919000000001")])]


def test_identical_wording_alone_is_held_not_merged():
    out = Linker().run([Item("x", INVEST, "investment"), Item("y", INVEST, "investment")])
    assert out["campaigns"] == []
    assert [l["status"] for l in out["links"]] == ["held"]


def test_question_shows_both_answers_for_a_shared_phone():
    q = next(q for q in Linker().run(shared_phone_items(), with_questions=True)["questions"] if q["kind"] == "identifier")
    assert q["key"] == "phone:+919000000001"
    assert q["answers"]["same"]["merges"] == [[["a1", "a2"], ["d1"], ["d2"]]]
    assert q["answers"]["different"]["merges"] == [] and q["answers"]["different"]["held_links_cleared"] > 0


def corroborated_items():
    """a1-a3 are one operation; a3 is tied to it only by the shared phone plus the same story. d1/d2 are unrelated."""
    return [*shared_phone_items(), Item("a3", INVEST, "investment", [("phone", "+919000000001")])]


def ask(items, ov=None):
    return next(q for q in Linker().run(items, ov, with_questions=True)["questions"] if q["kind"] == "identifier")


def test_not_the_same_keeps_supported_links_but_decoy_removes_them():
    items = corroborated_items()
    q = ask(items)
    assert groups(Linker().run(items)) == [["a1", "a2", "a3"]]
    shared = Linker().run(items, apply_answer(Overrides(), q, "different"))
    assert groups(shared) == [["a1", "a2", "a3"]]
    assert shared["stats"]["held"] == 0                       # the question is settled, nothing left waiting
    assert shared["flagged_identifiers"][0]["officer_status"] == "shared"
    decoy = Linker().run(items, apply_answer(Overrides(), q, "exclude"))
    assert "+919000000001" not in [e["value"] for l in decoy["links"] for e in l["evidence"]]
    assert ["a1", "a2", "a3"] not in groups(decoy)


def test_shared_contact_never_links_alone_even_when_no_longer_flagged():
    two = [Item("p", INVEST, "investment", [("phone", "+919000000002")]), Item("q", RENT, "rental", [("phone", "+919000000002")])]
    assert groups(Linker().run(two)) == [["p", "q"]]           # too few complaints to be flagged
    out = Linker().run(two, Overrides(shared_identifiers={"phone:+919000000002"}))
    assert out["campaigns"] == [] and out["links"][0]["status"] == "removed"


def test_changing_an_answer_replaces_the_previous_one():
    q = ask(shared_phone_items())
    ov = apply_answer(apply_answer(apply_answer(Overrides(), q, "exclude"), q, "different"), q, "same")
    assert (ov.genuine_identifiers, ov.shared_identifiers, ov.decoy_identifiers) == ({q["key"]}, set(), set())


def test_payment_questions_keep_the_old_meaning_and_offer_no_third_answer():
    items = [Item("t1", INVEST, "investment", [("upi", "mule@okicici")]), Item("t2", COURIER, "courier", [("upi", "mule@okicici")]),
             Item("t3", RENT, "rental", [("upi", "mule@okicici")])]
    q = ask(items)
    assert set(q["answers"]) == {"same", "different"}
    assert apply_answer(Overrides(), q, "different").decoy_identifiers == {"upi:mule@okicici"}
    with pytest.raises(ValueError):
        apply_answer(Overrides(), q, "exclude")


@pytest.mark.parametrize("answer", ["same", "different", "exclude"])
def test_preview_matches_real_recalculation(answer):
    from bench.evaluate import to_items
    from vestige.extract import Extractor
    items, _ = to_items(generate(7), Extractor(), seed=7)
    before = Linker().run(items, with_questions=True)
    assert {q["kind"] for q in before["questions"]} >= {"identifier", "phrase"}
    owner = {m: tuple(c["members"]) for c in before["campaigns"] for m in c["members"]}
    for q in [q for q in before["questions"] if answer in q["answers"]]:
        after = Linker().run(items, apply_answer(Overrides(), q, answer))
        effect = q["answers"][answer]
        got = {tuple(c["members"]) for c in after["campaigns"]}
        for merge in effect["merges"]:
            assert tuple(sorted(m for g in merge for m in g)) in got
        if not effect["merges"] and not effect["splits"]:
            assert got == set(owner.values())


def test_distinctive_word_raises_a_question_and_the_answer_sticks():
    a = [Item(f"a{i}", INVEST + " code word ZORBLAT", "investment", [("upi", "one@ybl")]) for i in range(3)]
    b = [Item(f"b{i}", COURIER + " code word ZORBLAT", "courier", [("upi", "two@ybl")]) for i in range(3)]
    items = a + b
    out = Linker().run(items, with_questions=True)
    assert groups(out) == [["a0", "a1", "a2"], ["b0", "b1", "b2"]]      # the word alone changes nothing
    q = next(q for q in out["questions"] if q["kind"] == "phrase")
    assert "zorblat" in q["value"]
    assert groups(Linker().run(items, apply_answer(Overrides(), q, "same"))) == [["a0", "a1", "a2", "b0", "b1", "b2"]]
    again = Linker().run(items, apply_answer(Overrides(), q, "different"), with_questions=True)
    assert all(x["kind"] != "phrase" for x in again["questions"])
    with pytest.raises(ValueError):
        apply_answer(Overrides(), q, "maybe")


def test_ordinary_shared_words_do_not_raise_a_question():
    a = [Item(f"a{i}", INVEST + " then somehow vanished on WhatsApp", "investment", [("upi", "one@ybl")]) for i in range(3)]
    b = [Item(f"b{i}", COURIER + " then somehow vanished on WhatsApp", "courier", [("upi", "two@ybl")]) for i in range(3)]
    assert all(q["kind"] != "phrase" for q in Linker().run(a + b, with_questions=True)["questions"])


def test_officer_confirmed_pair_joins_without_other_evidence():
    items = [Item("p", INVEST, "investment"), Item("q", RENT, "rental")]
    assert groups(Linker().run(items, Overrides(confirmed_pairs={("p", "q")}))) == [["p", "q"]]


def test_linking_config_without_question_settings_is_rejected():
    cfg = {**config.load("linking"), "questions": {}}
    with pytest.raises(ValueError, match="questions.likelihood"):
        config.validate("linking", cfg)


def test_answer_endpoint_applies_audits_and_checks_permission(temp_db):
    from tests.test_api import _client, _login
    from vestige import db, ownership, pipeline
    c = _client(temp_db)
    for it in shared_phone_items():
        db.run("INSERT INTO complaints(complaint_id,narrative,fraud_type) VALUES(?,?,?)", (it.id, it.text, it.category))
        for t, v in it.identifiers:
            db.run("INSERT INTO indicators(complaint_id,type,value,normalized,role) VALUES(?,?,?,?,'suspect')", (it.id, t, v, v))
            ownership.record(it.id, t, v, "suspect", True, "an")          # confirmed, as the default setting requires
    pipeline.recompute_campaigns()
    _login(c, "an", "analyst-pass-1")
    q = c.get("/api/questions").json()["questions"][0]
    assert c.post(f"/api/questions/{q['id']}/answer", json={"answer": "maybe"}).status_code == 400
    assert c.post("/api/questions/Q-NONE/answer", json={"answer": "same"}).status_code == 404
    assert c.post(f"/api/questions/{q['id']}/answer", json={"answer": "same", "remarks": "checked"}).status_code == 200
    assert c.get("/api/campaigns").json()["campaigns"][0]["members"] == ["a1", "a2", "d1", "d2"]
    assert db.one("SELECT * FROM audit WHERE action='question_same'")
    assert c.post(f"/api/questions/{q['id']}/answer", json={"answer": "same"}).status_code == 404   # already answered
    _login(c, "adm", "admin-pass-1")
    assert c.post(f"/api/questions/{q['id']}/answer", json={"answer": "same"}).status_code == 403


def test_api_stores_shared_and_decoy_separately_and_protects_payment_ids(temp_db):
    from tests.test_api import _client, _login
    from vestige import db, ownership, pipeline
    c = _client(temp_db)
    for it in corroborated_items():
        db.run("INSERT INTO complaints(complaint_id,narrative,fraud_type) VALUES(?,?,?)", (it.id, it.text, it.category))
        for t, v in it.identifiers:
            db.run("INSERT INTO indicators(complaint_id,type,value,normalized,role) VALUES(?,?,?,?,'suspect')", (it.id, t, v, v))
            ownership.record(it.id, t, v, "suspect", True, "an")          # confirmed, as the default setting requires
    pipeline.recompute_campaigns()
    _login(c, "an", "analyst-pass-1")
    members = lambda: c.get("/api/campaigns").json()["campaigns"][0]["members"]  # noqa: E731
    q = c.get("/api/questions").json()["questions"][0]
    assert c.post(f"/api/questions/{q['id']}/answer", json={"answer": "different"}).status_code == 200
    assert db.one("SELECT action FROM identifier_overrides")["action"] == "shared"
    assert members() == ["a1", "a2", "a3"]
    override = lambda key, action: c.post("/api/identifiers/override", json={"key": key, "action": action}).status_code  # noqa: E731
    assert override(q["key"], "clear") == 200 and c.get("/api/questions").json()["questions"][0]["id"] == q["id"]
    assert c.post(f"/api/questions/{q['id']}/answer", json={"answer": "exclude"}).status_code == 200
    assert db.one("SELECT action FROM identifier_overrides")["action"] == "decoy"
    assert members() == ["a1", "a2"]
    assert override("upi:op@ybl", "shared") == 400
