from vestige.extract import Extractor, ground


def by_type(inds):
    out = {}
    for i in inds:
        out.setdefault(i.type, set()).add(i.normalized)
    return out


def test_deobfuscated_url_keeps_source_offsets():
    text = "they sent hxxps://quickprofit-trade[.]xyz/login to me"
    inds = Extractor().extract(text)
    url = next(i for i in inds if i.type == "url")
    assert url.normalized == "https://quickprofit-trade.xyz/login"
    assert text[url.start:url.end] == "hxxps://quickprofit-trade[.]xyz/login"
    assert "quickprofit-trade.xyz" in by_type(inds)["domain"]


def test_complainant_values_never_marked_suspect():
    text = "My mobile number is 9876543210. They called from +91 98400 12345."
    inds = Extractor().extract(text, complainant_values={"+919876543210"})
    roles = {i.normalized: i.role for i in inds if i.type == "phone"}
    assert roles["+919876543210"] == "complainant"
    assert roles["+919840012345"] == "suspect"


def test_upi_is_not_confused_with_email_and_known_helpline_is_reference():
    inds = Extractor().extract("Paid to qpdesk77@ybl, mail me at help.desk@gmail.com, called 1800 11 2211")
    t = by_type(inds)
    assert t["upi"] == {"qpdesk77@ybl"}
    assert t["email"] == {"help.desk@gmail.com"}
    helpline = next(i for i in inds if i.normalized == "+911800112211")
    assert helpline.role == "reference"


def test_upi_deep_link_payee_and_bank_account_cue():
    inds = Extractor().extract("scan upi://pay?pa=quick.pay@okaxis&pn=Ravi and A/c no 50100234567890 IFSC HDFC0001234")
    t = by_type(inds)
    assert "quick.pay@okaxis" in t["upi"]
    assert t["bank_account"] == {"50100234567890"}


def test_llm_proposals_are_grounded_against_source():
    text = "Telegram channel quickprofit_vip asked me to pay"
    accepted, rejected = ground([{"type": "telegram", "value": "quickprofit_vip"}, {"type": "upi", "value": "invented@ybl"}], text)
    assert [a.normalized for a in accepted] == ["quickprofit_vip"]
    assert rejected[0]["value"] == "invented@ybl"
