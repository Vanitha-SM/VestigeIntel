"""Each confirmed website type has its own sentence, and Tamil is never printed as boxes."""
import json
import re

import pytest

from vestige import config, db, notices

REMARK = "புகாரை சரிபார்த்தேன்"


def draft(kind="phishing", remarks=""):
    wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES(?,'n.xyz',?)", (f"http://n.xyz/{kind}", db.now()))
    db.run("INSERT INTO website_complaints VALUES(?, 'C-7')", (wid,))
    db.run("INSERT INTO assessments(website_id,ts,current,risk,payment) VALUES(?,?,1,?,'{}')", (wid, db.now(), json.dumps({"flags": [{"id": "D1", "name": "Domain recently registered", "reason": "9 days"}]})))
    db.run("INSERT INTO reviews(target_type,target_id,username,ts,decision,value,remarks,evidence) VALUES('website',?,'an',?,'accept',?,?,'')",
           (str(wid), db.now(), json.dumps({"website_type": kind}), remarks))
    return wid


def test_every_type_has_its_own_sentence_and_no_unconfirmed_finding(temp_db):
    kinds = [k["id"] for k in config.load("categories")["website_types"] if k["id"] != "benign"]
    texts = {k: notices.grounds(notices._context(draft(k))) for k in kinds}
    assert all(texts.values()) and len(set(texts.values())) == len(kinds)
    assert not any(re.search(r"the listed|this website|recently registered|n\.xyz", t, re.I) for t in texts.values())     # it defines the type only


def test_the_sentence_reaches_the_word_file(temp_db):
    from docx import Document
    n = notices.generate(draft("fake_loan", REMARK), "an")
    d = Document(str(config.abs_data(db.one("SELECT docx_path FROM notices WHERE id=?", (n["id"],))["docx_path"])))
    text = [p.text for p in d.paragraphs]
    assert config.load("notice_templates")["type_grounds"]["fake_loan"] in text and "Domain recently registered" not in " ".join(text)
    assert REMARK in [c.text for row in d.tables[0].rows for c in row.cells]


def test_tamil_goes_to_the_browser_and_plain_text_does_not(temp_db, monkeypatch):
    used = []
    monkeypatch.setattr(notices, "_pdf_browser", lambda ctx, ref, path: (used.append(ref), path.write_bytes(b"%PDF-")))
    notices.generate(draft("phishing", "Checked the page"), "an")
    assert used == []
    notices.generate(draft("fake_bank", REMARK), "an")
    notices.generate(draft("fake_job", "Asked for ₹500"), "an")
    assert len(used) == 2


def test_without_a_browser_the_pdf_points_to_the_word_file(temp_db, monkeypatch):
    def broken(*a):
        raise RuntimeError("no browser")
    drawn = []
    monkeypatch.setattr(notices, "_pdf_browser", broken)
    from reportlab import platypus
    real = platypus.Paragraph
    monkeypatch.setattr(platypus, "Paragraph", lambda text, style: (drawn.append(text), real(text, style))[1])
    n = notices.generate(draft("fake_bank", REMARK), "an")
    assert config.abs_data(db.one("SELECT pdf_path FROM notices WHERE id=?", (n["id"],))["pdf_path"]).read_bytes()[:4] == b"%PDF"
    assert not any(REMARK in t for t in drawn) and any("See the Word version" in t for t in drawn)
    assert db.one("SELECT 1 FROM audit WHERE action='notice_pdf_fallback'")


def test_the_browser_prints_a_real_pdf(temp_db):
    from vestige import capture
    if capture._launch_test():
        pytest.skip("no browser on this computer")
    n = notices.generate(draft("fake_bank", REMARK + " <script>x</script>"), "an")
    data = config.abs_data(db.one("SELECT pdf_path FROM notices WHERE id=?", (n["id"],))["pdf_path"]).read_bytes()
    assert data[:4] == b"%PDF" and b"Nirmala" in data and not db.one("SELECT 1 FROM audit WHERE action='notice_pdf_fallback'")
