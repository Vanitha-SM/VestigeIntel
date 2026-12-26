"""Suspect columns are read by what the column says, and nothing in them is dropped without a word."""
import pytest

from vestige.extract import Extractor

HEAD = "Acknowledgement No,Crime Additional Information,Suspect Bank Account,Suspect Social Media ID,Suspect UPI,Suspect Website,Suspect Mobile No\n"


def read(column, value, narrative=""):
    found = Extractor().extract_field(value, column, narrative)
    assert all(i.role == "suspect" for i in found)
    return sorted((i.type, i.normalized) for i in found)


@pytest.mark.parametrize("value,expected", [
    ("123456789012", ["123456789012"]), ("1234 5678 9012", ["123456789012"]), ("SBI 50100123456789 IFSC SBIN0001234", ["50100123456789"]),
    ("123456789012 / 987654321098", ["123456789012", "987654321098"]), ("123456789012; 987654321098", ["123456789012", "987654321098"]),
    ("9876501234", ["9876501234"]),                       # some payment banks use the mobile number as the account number
    ("9876501234@ybl", []), ("mobile 9876501234", []), ("NA", []), ("XXXX1234", []),
])
def test_account_column(value, expected):
    found = read("account", value)
    assert [v for t, v in found if t == "bank_account"] == expected
    if expected:
        assert not [v for t, v in found if t == "phone"]


@pytest.mark.parametrize("value,narrative,expected", [
    ("telegram: quick_profit_vip", "", [("telegram", "quick_profit_vip")]), ("@quick_profit_vip", "", [("social_handle", "quick_profit_vip")]),
    ("quick_profit_vip", "They added me to a Telegram group", [("telegram", "quick_profit_vip")]),
    ("quick_profit_vip", "First on Telegram, then on Instagram", [("social_handle", "quick_profit_vip")]),
    ("Instagram - goldshop.in22, telegram @gold_vip", "", [("instagram", "goldshop.in22"), ("telegram", "gold_vip")]),
    ("https://t.me/gold_vip", "", [("telegram", "gold_vip")]), ("Rahul Sharma", "", []), ("Facebook", "", []), ("not known", "", []),
])
def test_social_column(value, narrative, expected):
    assert read("social", value, narrative) == expected


def test_upi_and_website_columns_accept_unlisted_endings():
    assert read("upi", "shop77@newbank") == [("upi", "shop77@newbank")]
    assert ("domain", "secure-pay.example") in read("url", "secure-pay.example/login")


def test_the_span_points_at_the_cell_text():
    value = "Telegram: @Gold_VIP"
    i = Extractor().extract_field(value, "social")[0]
    assert value[i.start:i.end].strip("@") == "Gold_VIP"


def test_columns_reach_linking_and_unread_cells_are_reported(temp_db):
    from vestige import db, ingest, ownership, pipeline
    r = ingest.ingest("a.csv", (HEAD + "C1,Cheated of money.,123456789012,gold_vip,,,\nC2,Lost my savings to a caller.,123456789012,,,,\n"
                                "C3,Cheated.,1.23457E+11,Rahul Sharma,,,NA\n").encode(), "an")
    for cid in r["imported"]:
        pipeline.process_complaint(cid)
    assert [x["complaint_id"] for x in db.rows("SELECT complaint_id FROM indicators WHERE type='bank_account' AND normalized='123456789012' ORDER BY complaint_id")] == ["C1", "C2"]
    assert any(q["value"] == "123456789012" and len(q["complaints"]) == 2 for q in ownership.queue()["items"])       # an officer is asked about it
    reasons = [p["reason"] for p in r["problems"]]
    assert len(reasons) == 2 and "digits are lost" in reasons[0] and "Rahul Sharma" in reasons[1]


def test_a_repeated_number_adds_its_new_suspects_once(temp_db):
    from vestige import db, ingest, pipeline
    ingest.ingest("a.csv", (HEAD + "C1,Cheated of money.,,,one@ybl,,\n").encode(), "an")
    again = (HEAD + "C1,Cheated of money.,123456789012,,two@ybl,,\nC1,Another story.,,,one@ybl,,\n").encode()
    r = ingest.ingest("b.csv", again, "an")
    assert (r["imported"], r["duplicates"], r["updated"]) == ([], ["C1", "C1"], ["C1"])
    assert "new suspect details added" in r["problems"][0]["reason"] and "different complaint text was not kept" in r["problems"][1]["reason"]
    pipeline.process_complaint("C1")
    assert {x["normalized"] for x in db.rows("SELECT normalized FROM indicators")} == {"one@ybl", "two@ybl", "123456789012"}
    assert "updated=1" in db.one("SELECT * FROM audit ORDER BY id DESC LIMIT 1")["detail"]
    assert ingest.ingest("b.csv", again, "an")["updated"] == []                  # importing the same file again changes nothing


@pytest.mark.parametrize("text,domain", [
    ("the site was secure-pay.cyou", "secure-pay.cyou"), ("I lost my money.in total 5000", None), ("they blocked my account.Me and my wife", None),
    ("visited the site money.in yesterday", "money.in"), ("rupee-fast.in took it", "rupee-fast.in"), ("open www.money.in", "money.in"),
])
def test_missing_spaces_are_not_websites(text, domain):
    assert [i.normalized for i in Extractor().extract(text) if i.type == "domain"] == ([domain] if domain else [])


@pytest.mark.parametrize("text,expected", [
    ("Follow quick_profit_vip on Telegram", [("telegram", "quick_profit_vip")]), ("the telegram channel is gold88 they said", [("telegram", "gold88")]),
    ("instagram page: gold.shop_1", [("instagram", "gold.shop_1")]), ("joined the telegram group yesterday", []), ("on telegram he said 5000", []),
])
def test_handles_without_an_at_sign(text, expected):
    assert [(i.type, i.normalized) for i in Extractor().extract(text)] == expected
