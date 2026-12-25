import random

import pytest
from openpyxl import load_workbook

from tools import dataset


@pytest.fixture
def packs(tmp_path):
    dataset.make_packs(tmp_path, 6, rows=5, r=random.Random(1))
    return tmp_path, dataset.load_registry(tmp_path)["writers"]


def fill(root, writer, rows):
    path = root / "packs" / f"{writer}.xlsx"
    wb = load_workbook(path)
    for i, row in enumerate(rows, start=2):
        for col, value in enumerate(row, start=2):
            wb["Write here"].cell(i, col).value = value
    out = root / f"{writer}_returned.xlsx"
    wb.save(out)
    return out


def of(writers, portion):
    return next(w for w, v in writers.items() if v["portion"] == portion)


def test_test_writers_are_chosen_up_front_and_no_value_is_issued_twice(packs):
    root, writers = packs
    assert sorted(w["portion"] for w in writers.values()) == ["human-dev"] * 4 + ["human-test"] * 2
    values = [v for w in writers.values() for v in w["issued"].values()]
    assert len(values) == len(set(values))
    before = {k: v["portion"] for k, v in writers.items()}
    dataset.make_packs(root, 1)
    after = dataset.load_registry(root)["writers"]
    assert {k: after[k]["portion"] for k in before} == before and "W07" in after
    # neither the workbook nor its name tells the writer which portion they are in
    text = " ".join(str(c.value) for ws in load_workbook(root / "packs" / "W01.xlsx") for r in ws.iter_rows() for c in r)
    assert "human-test" not in text and "human-dev" not in text


def test_human_and_ai_text_are_filed_apart_even_for_a_test_writer(packs):
    root, writers = packs
    w = of(writers, "human-test")
    d = writers[w]["issued"]
    p = d["P1"]
    path = fill(root, w, [
        ("English", "a", f"He called from {p[:5]} {p[5:]} and I paid {d['U1']}", "P1, U1", "", "I wrote it myself"),
        ("Tanglish", "", f"avan site {d['W1'].replace('.', ' dot ')} nu sonnaan", "W1", "", "AI wrote it"),
        ("Tamil", "", f"என் எண் {d['P2']}", "", "P2", "AI helped me")])
    r = dataset.check(root, path)
    assert r["errors"] == [] and r["review"] == []
    assert r["filed"] == {"human-dev": 0, "human-test": 1, "ai": 2}
    human = dataset.load_cases(root, "human-test")
    assert human["english"][0]["want"] == [f"phone:+91{p}:s", f"upi:{d['U1']}:s"]
    ai = dataset.load_cases(root, "ai")
    assert {c["source"] for rows in ai.values() for c in rows} == {"ai-assisted", "ai-generated"}


def test_details_that_were_not_issued_need_a_person_to_look(packs):
    root, writers = packs
    w = of(writers, "human-dev")
    d = writers[w]["issued"]
    path = fill(root, w, [
        ("English", "", "He called from 98400 12345 and used ravi@okaxis", "", "", "I wrote it myself"),
        ("English", "", f"Order {d['R1']} was paid to {d['U2']}", "", "", "I wrote it myself"),
        ("English", "", f"I paid {d['U3']}", "U3", "U3", "I wrote it myself"),
        ("English", "", f"Paid to {d['U4']}", "U4", "", "")])
    r = dataset.check(root, path)
    assert sum(r["filed"].values()) == 0
    assert "9840012345" in r["review"][0] and "ravi@okaxis" in r["review"][0]
    assert "U2" in r["review"][1] and "R1" not in r["review"][1]
    assert "both" in r["errors"][0] and "how it was written" in r["errors"][1]
    assert dataset.check(root, path, reviewed={1})["filed"]["human-dev"] == 1


def test_messy_ways_of_writing_an_issued_detail_are_not_flagged():
    issued = {"P1": "9840012345", "U1": "amber.kite1234@ybl", "W1": "amber-kite1234.co.in", "T1": "gold_kite1234"}
    text = ("9 8 4 0 0 1 2 3 4 5, +91 98400-12345, amber.kite1234 (at) ybl, amber.kite1234 @ ybl, amber-kite1234 dot co dot in, "
            "telegram @gold_kite1234, t.me/gold_kite1234, Rs 1,50,000 on 12-09-2026")
    assert dataset.unissued(text, issued) == []


def test_changed_file_is_refused_and_locked_portion_hides_mistakes(packs, monkeypatch):
    root, writers = packs
    w = of(writers, "human-test")
    dataset.check(root, fill(root, w, [("English", "", f"I paid {writers[w]['issued']['U1']}", "U1", "", "I wrote it myself")]))
    from bench import extraction
    monkeypatch.setattr(dataset, "ROOT", root)
    monkeypatch.setattr("sys.argv", ["x", "--cases", "human-test", "--misses"])
    with pytest.raises(SystemExit, match="not available"):
        extraction.main()
    monkeypatch.setattr("sys.argv", ["x", "--cases", "human-test"])
    extraction.main()
    assert len((root / "test_runs.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    f = root / "accepted" / "human-test" / f"{w}.jsonl"
    f.write_text(f.read_text(encoding="utf-8").replace("I paid", "I sent"), encoding="utf-8")
    with pytest.raises(SystemExit, match="changed after"):
        dataset.load_cases(root, "human-test")
