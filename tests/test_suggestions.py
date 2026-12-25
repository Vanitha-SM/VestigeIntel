"""Training text, scoring and model replies for the type and whose-detail questions. No model is needed."""
import json
import re

import pytest

from bench import suggestions
from tools import make_training_text as made, prepare_training
from vestige import llm
from vestige.extract import Extractor


def _sentences(split):
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            [walk(v) for k, v in x.items() if k != "fraud"]
        elif isinstance(x, list):
            [walk(v) for v in x]
    walk(made.templates(split))
    return sorted(set(out))


def _grams(s):
    s = re.sub(r"\{\w+\}|\W+", " ", s.lower())
    return {s[i:i + 4] for i in range(len(s) - 3)}


def test_development_templates_are_not_near_copies_of_training_ones():
    train = [(_grams(s), s) for s in _sentences("train") if len(s) > 60]
    for s in (s for s in _sentences("dev") if len(s) > 60):
        g = _grams(s)
        worst = max(train, key=lambda t: len(g & t[0]) / len(g | t[0]))
        assert len(g & worst[0]) / len(g | worst[0]) < 0.45, (s, worst[1])
    assert not set(_sentences("train")) & set(_sentences("dev"))


def test_generation_is_repeatable_labelled_and_balanced():
    rows = made.generate("dev", 72)
    assert rows == made.generate("dev", 72) and all(r["source"] == "AI-generated" for r in rows)
    assert len({(r["fraud_type"], r["language"]) for r in rows}) == 36
    texts = " ".join(r["text"] for r in rows)
    assert "{" not in texts and all(d["role"] in ("suspect", "victim") for r in rows for d in r["details"])


def test_new_own_detail_phrases_and_quoted_speech():
    role = lambda t: next(i.role for i in Extractor().extract(t) if i.type in ("phone", "upi"))  # noqa: E731
    assert role("I paid from ravi.k22@okaxis yesterday") == "complainant" == role("reach me on 9840012345")
    assert role("என் UPI ஐடி ravi.k22@okaxis") == "complainant"
    assert role('He said "my number is 9840012345, call me"') != "complainant"
    assert role("They called me from 9840012345") != "complainant"


def test_requests_and_replies_are_held_to_the_allowed_answers(monkeypatch):
    prompt, schema = llm.types_request("lost money")
    assert set(schema["properties"]) == {"fraud_type"} and "Website types" not in prompt
    assert set(llm.types_request("lost money", "Title", "text")[1]["properties"]) == {"fraud_type", "website_type"}
    reply = {}
    monkeypatch.setattr(llm, "_call", lambda *a, **k: reply.get("x"))
    for bad in (None, {}, {"fraud_type": "invented"}, ["loan"]):
        reply["x"] = bad
        assert llm.suggest_types("m", "text") is None
    for bad in (None, {"owners": ["victim"]}, {"owners": ["victim", "bank"]}):
        reply["x"] = bad
        assert llm.suggest_owners("m", "text", ["a", "b"]) is None
    reply["x"] = {"owners": ["victim", "suspect"]}
    assert llm.suggest_owners("m", "text", ["a", "b"]) == ["victim", "suspect"]


def _answers(rows, types, flip=()):
    ex = Extractor()
    return {"types": [types(r) for r in rows], "seconds": [0.5] * len(rows),
            "owners": [["suspect" if i["truth"] == "suspect" and "suspect" not in flip else "victim" for i in suggestions.owned(r, ex)] for r in rows]}


def test_limits_reject_failed_replies_and_new_mistakes():
    rows = made.generate("dev", 72)
    right = lambda r: {"fraud_type": r["fraud_type"], "website_type": (r["page"] or {}).get("website_type")}  # noqa: E731
    rules = suggestions.run(rows, None)
    good = suggestions.compare(rows, rules, _answers(rows, right))
    assert good["fraud_type"]["passes"] and good["fraud_type"]["wrong_answers_added"] == 0 and good["owners"]["passes"]
    assert not suggestions.compare(rows, rules, _answers(rows, right, flip=("suspect",)))["owners"]["passes"]
    silent = {"types": [None] * len(rows), "owners": [None] * len(rows), "seconds": [0.1] * len(rows)}
    assert not any(v["passes"] for v in suggestions.compare(rows, rules, silent).values())
    assert json.dumps(good)


@pytest.mark.parametrize("name", ["templates_train", "templates_dev", "plain_train", "plain_dev"])
def test_templates_say_they_are_ai_generated(name):
    assert (made.ROOT / f"{name}.yaml").read_text(encoding="utf-8").startswith("# AI-GENERATED TEXT")


def test_only_training_rows_are_accepted_and_answers_are_the_labels():
    rows = made.generate("train", 72)
    pairs = prepare_training.examples(rows)
    assert len(pairs) > 72 and all("Reply with JSON only" in p["prompt"] for p in pairs)
    with pytest.raises(SystemExit):
        prepare_training.examples(made.generate("dev", 1))
