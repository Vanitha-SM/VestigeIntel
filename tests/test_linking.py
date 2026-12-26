"""Linking behaviour that distinguishes Vestige from connected components."""
import pytest

from vestige.linking import Item, Linker, Overrides, baseline_connected_components

INVEST = "They added me to a VIP stock group promising guaranteed daily profit and asked me to invest more to unlock withdrawal"
INVEST2 = "VIP stock group promised guaranteed daily profit, I invested more money to unlock withdrawal but could not withdraw"
COURIER = "Parcel held at customs with illegal items, the officer on video call threatened arrest and asked for verification money"
RENT = "House owner said he is in the army and asked advance for the flat, after paying he stopped responding"
LOAN = "Instant loan app asked processing fee and insurance charges but the loan amount was never credited"


def assignment_groups(assign):
    groups = {}
    for k, v in assign.items():
        groups.setdefault(v, set()).add(k)
    return sorted(sorted(g) for g in groups.values())


def test_uncorroborated_decoy_contact_is_flagged_and_held_not_merged():
    items = [
        Item("a1", INVEST, "investment", [("upi", "op@ybl"), ("phone", "+919000000001")]),
        Item("a2", INVEST2, "investment", [("upi", "op@ybl")]),
        Item("d1", COURIER, "courier", [("phone", "+919000000001")]),
        Item("d2", RENT, "rental", [("phone", "+919000000001")]),
    ]
    out = Linker().run(items)
    flagged = {f["value"] for f in out["flagged_identifiers"]}
    assert "+919000000001" in flagged
    held = [l for l in out["links"] if l["status"] == "held"]
    assert held and all("+919000000001" in [e["value"] for e in l["evidence"]] for l in held)
    camp = next(c for c in out["campaigns"] if "a1" in c["members"])
    assert camp["members"] == ["a1", "a2"]
    # the baseline merges everything through the shared phone
    assert assignment_groups(baseline_connected_components(items)) == [["a1", "a2", "d1", "d2"]]


def test_repeated_payment_identifier_stays_strong_across_different_narratives():
    items = [Item("t1", INVEST, "investment", [("upi", "mule@okicici")]),
             Item("t2", LOAN, "loan", [("upi", "mule@okicici")]),
             Item("t3", RENT, "rental", [("upi", "mule@okicici")])]
    out = Linker().run(items)
    assert out["stats"]["held"] == 0
    assert out["campaigns"][0]["members"] == ["t1", "t2", "t3"]
    flag = out["flagged_identifiers"][0]
    assert flag["value"] == "mule@okicici" and flag["holds_links"] is False


def test_tiers_one_strong_identifier_is_suspected_two_kinds_is_strong():
    items = [Item("x", INVEST, "investment", [("upi", "a@ybl"), ("telegram", "vipgroup")]),
             Item("y", INVEST2, "investment", [("upi", "a@ybl"), ("telegram", "vipgroup")]),
             Item("z", LOAN, "loan", [("upi", "a@ybl")])]
    links = {(l["a"], l["b"]): l["tier"] for l in Linker().run(items)["links"]}
    assert links[("x", "y")] == "strong"
    assert links[("x", "z")] == "suspected"


def test_site_attributes_reached_through_the_same_domain_are_not_extra_evidence():
    items = [Item("p", INVEST, "investment", [("domain", "x.xyz"), ("kit", "ff00ff00ff00ff00", "x.xyz"), ("ip", "203.0.113.1", "x.xyz")]),
             Item("q", LOAN, "loan", [("domain", "x.xyz"), ("kit", "ff00ff00ff00ff00", "x.xyz"), ("ip", "203.0.113.1", "x.xyz")])]
    link = Linker().run(items)["links"][0]
    assert [e["type"] for e in link["evidence"]] == ["domain"]
    assert link["tier"] == "suspected"


def test_kit_dna_links_rotated_domains():
    items = [Item("w1", INVEST, "investment", [("domain", "qp-trade.xyz"), ("kit", "ff00ff00ff00ff00", "qp-trade.xyz")]),
             Item("w2", INVEST2, "investment", [("domain", "other-name.top"), ("kit", "ff00ff00ff00ff01", "other-name.top")])]
    out = Linker().run(items)
    assert out["campaigns"] and out["campaigns"][0]["members"] == ["w1", "w2"]
    assert any(e["type"] == "kit_near" for e in out["links"][0]["evidence"])


def test_officer_removal_and_decoy_marking_recompute_campaigns():
    items = [Item("a", INVEST, "investment", [("upi", "a@ybl")]), Item("b", INVEST2, "investment", [("upi", "a@ybl")])]
    assert Linker().run(items, Overrides(removed_pairs={("a", "b")}))["campaigns"] == []
    assert Linker().run(items, Overrides(decoy_identifiers={"upi:a@ybl"}))["campaigns"] == []


def test_known_helpline_and_cdn_ip_count_for_little():
    lk = Linker()
    assert lk.weight("phone", "1930")[0] < 0.1
    assert lk.weight("ip", "104.21.44.10")[0] < 0.1
    assert lk.weight("upi", "x@ybl")[0] >= 0.8


K1, K2, K3 = "ff00ff00ff00ff00", "ff00ff00ff00ff01", "00ff00ff00ff0f0f"


def _kits(items):
    links = Linker().run(items)["links"]
    return [(e["type"], e["weight"]) for l in links for e in l["evidence"] if e["type"].startswith("kit_")]


def test_a_match_on_any_captured_page_links_two_sites_and_counts_once():
    one = [Item("a", INVEST, "investment", [("domain", "p.xyz"), ("kit", K1, "p.xyz")]),
           Item("b", LOAN, "loan", [("domain", "q.top"), ("kit", K1, "q.top")])]
    assert len(_kits(one)) == 1
    # more pages on both sites: another exact match and several near ones, still one piece of evidence with the same weight
    many = [Item("a", INVEST, "investment", one[0].identifiers + [("kit", K2, "p.xyz"), ("kit", K3, "p.xyz")]),
            Item("b", LOAN, "loan", one[1].identifiers + [("kit", K2, "q.top"), ("kit", K3, "q.top")])]
    assert _kits(many) == _kits(one) and _kits(one)[0][0] == "kit_exact"
    # a second pair of sites is separate evidence
    two = [Item("a", INVEST, "investment", one[0].identifiers + [("domain", "r.xyz"), ("kit", K3, "r.xyz")]),
           Item("b", LOAN, "loan", one[1].identifiers + [("domain", "s.top"), ("kit", K3, "s.top")])]
    assert len(_kits(two)) == 2


def test_two_similar_pages_of_one_website_are_not_evidence():
    site = [("domain", "p.xyz"), ("kit", K1, "p.xyz"), ("kit", K2, "p.xyz")]
    assert _kits([Item("a", INVEST, "investment", site), Item("b", LOAN, "loan", site)]) == []


def test_every_captured_page_of_a_domain_keeps_its_fingerprint(temp_db):
    """The last page captured used to replace the others; a block page must not stand in for the site either."""
    from vestige import db, pipeline
    pages = [("p.xyz", "http://p.xyz/", K1, None), ("p.xyz", "http://p.xyz/deposit", K3, None), ("p.xyz", "http://p.xyz/x", "0" * 15 + "1", "CAPTCHA/bot protection"),
             ("q.top", "http://q.top/", K1, None)]
    for domain, url, kit, failure in pages:
        wid = db.run("INSERT INTO websites(url,domain,created_at) VALUES(?,?,?)", (url, domain, db.now()))
        db.run("INSERT INTO captures(website_id,ts,mode,profile,requested_url,kit,failure_reason) VALUES(?,?,?,?,?,?,?)", (wid, db.now(), "demo", "desktop", url, db.j({"simhash": kit}), failure))
    for cid, domain, text in (("a", "p.xyz", INVEST), ("b", "q.top", LOAN)):
        db.run("INSERT INTO complaints(complaint_id,narrative,fraud_type) VALUES(?,?,'other')", (cid, text))
        db.run("INSERT INTO indicators(complaint_id,type,value,normalized,role,verified) VALUES(?,'domain',?,?,'suspect',1)", (cid, domain, domain))
    items, _ = pipeline.linking_items()
    assert {i[1] for i in items[0].identifiers if i[0] == "kit"} == {K1, K3}
    assert [k for k, _ in _kits(items)] == ["kit_exact"]


def _four_sites(last_two):
    """Two complaints about losses on trading, two more with the given story, each through its own website with one common page."""
    return [Item(f"c{i}", text, cat, [("domain", f"site{i}.in"), ("kit", K1, f"site{i}.in")])
            for i, (text, cat) in enumerate([(INVEST, "investment"), (INVEST, "investment"), last_two, last_two])]


def test_a_page_shared_by_different_stories_is_held_and_one_storys_page_is_not():
    out = Linker().run(_four_sites((LOAN, "loan")), with_questions=True)
    assert sorted(c["members"] for c in out["campaigns"]) == [["c0", "c1"], ["c2", "c3"]]
    assert {(l["a"], l["b"]) for l in out["links"] if l["status"] == "held"} == {("c0", "c2"), ("c0", "c3"), ("c1", "c2"), ("c1", "c3")}      # held, not dropped
    flag = next(f for f in out["flagged_identifiers"] if f["type"] == "kit_exact")
    assert flag["holds_links"] and flag["complaints"] == 4 and len(flag["groups"]) == 2
    assert [q["type"] for q in out["questions"] if q["kind"] == "identifier"] == ["kit_exact"]
    same = Linker().run(_four_sites((INVEST, "investment")))
    assert len(same["campaigns"]) == 1 and not same["flagged_identifiers"] and same["stats"]["held"] == 0


def test_an_officer_can_release_or_reject_a_shared_page():
    items, key = _four_sites((LOAN, "loan")), f"kit_exact:{K1}"
    assert len(Linker().run(items, Overrides(genuine_identifiers={key}))["campaigns"]) == 1
    out = Linker().run(items, Overrides(shared_identifiers={key}))
    assert len(out["campaigns"]) == 2 and out["stats"]["held"] == 0 and out["flagged_identifiers"][0]["officer_status"] == "shared"


def test_a_link_with_its_own_support_is_not_held_by_a_shared_page():
    items = _four_sites((LOAN, "loan"))
    for i in (0, 2):
        items[i].identifiers.append(("upi", "same@ybl"))
    link = next(l for l in Linker().run(items)["links"] if (l["a"], l["b"]) == ("c0", "c2"))
    assert link["status"] == "active" and any(e["flagged"] for e in link["evidence"])


def test_the_shared_page_hold_can_be_switched_off_and_must_be_set():
    import copy
    from vestige import config
    cfg = copy.deepcopy(config.load("linking"))
    cfg["decoy"]["hold_shared_pages"] = False
    assert len(Linker(cfg).run(_four_sites((LOAN, "loan")))["campaigns"]) == 1
    del cfg["decoy"]["hold_shared_pages"]
    with pytest.raises(ValueError, match="hold_shared_pages"):
        config.validate("linking", cfg)
