"""Linking behaviour that distinguishes Vestige from connected components."""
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
