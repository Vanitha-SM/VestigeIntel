import pytest

from vestige.extract import Extractor, ground, merge_proposals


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


def test_llm_proposals_get_the_same_normal_form_as_the_rules():
    text = "whatsapp 98400 12345, channel @Gold_VIP, site WWW.Fast-Loan.in/apply, pay abc77(at)ybl, call 1930"
    items = [("whatsapp", "98400 12345"), ("telegram", "@Gold_VIP"), ("domain", "WWW.Fast-Loan.in/apply"), ("upi", "abc77(at)ybl"), ("phone", "1930")]
    accepted, rejected = ground([{"type": t, "value": v} for t, v in items], text)
    assert [a.normalized for a in accepted] == ["+919840012345", "gold_vip", "fast-loan.in", "abc77@ybl"]
    assert [r["value"] for r in rejected] == ["1930"]


def test_llm_proposals_of_the_wrong_shape_or_cut_short_are_rejected():
    text = "paid Rs 45000 from me.victim@gmail.com, ref 412398765432, gpay number, then https://a-b.in/x"
    bad = [("bank_account", "Rs 45000"), ("email", "victim@gmail.com"), ("upi", "412398765432"), ("upi", "gpay")]
    accepted, rejected = ground([{"type": t, "value": v} for t, v in bad], text)
    assert accepted == [] and len(rejected) == 4


def test_llm_values_the_rules_already_read_are_not_added_again():
    found = Extractor().extract("whatsapp 98400 12345")
    proposed, _ = ground([{"type": "phone", "value": "98400 12345"}], "whatsapp 98400 12345")
    assert merge_proposals(found, proposed) == []


def test_messy_forms_are_read_with_correct_source_spans():
    text = "gpay 9 8 4 0 0 1 2 3 4 5 ku, then loanhelp22 @ ybl, or ௯௮௪௦௦௧௨௩௪௬"
    inds = Extractor().extract(text)
    assert by_type(inds)["phone"] == {"+919840012345", "+919840012346"}
    upi = next(i for i in inds if i.type == "upi")
    assert upi.normalized == "loanhelp22@ybl" and text[upi.start:upi.end] == "loanhelp22 @ ybl"


def test_numbers_that_only_look_like_phones_are_ignored():
    for text in ("reference 624512345678 for Rs 45000", "card 6521 984 001 2345 11", "paid 9 8 4 0 0 1 2 3 4 5 6 7 units",
                 "order 9988776655443 lost"):
        assert not {"phone", "whatsapp"} & by_type(Extractor().extract(text)).keys(), text


def test_bare_social_links_become_handles_not_suspect_domains():
    t = by_type(Extractor().extract("see t.me/goldvip, instagram.com/gold.vip and fb.com/goldpage."))
    assert t["telegram"] == {"goldvip"} and t["instagram"] == {"gold.vip"} and t["facebook"] == {"goldpage"}
    assert "domain" not in t


def test_tamil_script_own_number_is_complainant():
    roles = {i.normalized: i.role for i in Extractor().extract("என் எண் 9876500033. அவர் எண் 9123400044")}
    assert roles["+919876500033"] == "complainant" and roles["+919123400044"] != "complainant"


def test_model_benchmark_refuses_a_missing_model_and_counts_failed_replies(monkeypatch):
    from bench import extraction
    from vestige import llm
    monkeypatch.setattr(llm, "installed", lambda model: False)
    monkeypatch.setattr("sys.argv", ["x", "--model", "absent:1b"])
    with pytest.raises(SystemExit, match="not installed"):
        extraction.main()
    monkeypatch.setattr(llm, "_call", lambda *a, **k: None)
    failed = []
    predict, _ = extraction.with_model(Extractor(), "some:1b", failed)
    assert [i.normalized for i in predict("pay abc@ybl")] == ["abc@ybl"] and failed == ["pay abc@ybl"]
