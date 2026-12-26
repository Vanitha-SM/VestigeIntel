"""A free host is not one website, and a contact shared by many unrelated complaints does not merge them, however many there are."""
import random

from vestige import register
from vestige.extract import Extractor, on_shared_host, registrable
from vestige.linking import Item, Linker


def test_each_site_on_a_free_host_is_its_own_domain():
    assert registrable("https-login.sbi-kyc.vercel.app") == "sbi-kyc.vercel.app" and registrable("www.shop.myshopify.com") == "shop.myshopify.com"
    assert registrable("a.b.co.in") == "b.co.in" and registrable("login.example.com") == "example.com" and registrable("vercel.app") == "vercel.app"
    assert on_shared_host("sbi-kyc.vercel.app") and not on_shared_host("sbi-kyc.in")
    assert ("domain", "kyc-update.vercel.app") in [(i.type, i.normalized) for i in Extractor().extract("we visited kyc-update.vercel.app")]


def test_blacklisting_one_site_leaves_its_neighbours_alone(temp_db):
    register.add_blacklist("sbi-kyc.vercel.app", "domain", "list", "2026-12-01", "phishing", 0.9, "Confirmed Blacklisted")
    assert register.domain_status("login.sbi-kyc.vercel.app")["status"] == "Blacklisted"
    assert register.domain_status("harmless-portfolio.vercel.app")["status"] == "New"
    assert register.lookalikes("sbi-kyc.vercel.app")["brand"]["brand"] == "sbi"                    # its own name is still checked


def test_the_hosts_own_registration_is_not_used_as_the_sites(temp_db):
    from vestige import domain_intel
    assert domain_intel.lookup("sbi-kyc.vercel.app")["_source"] == "not applicable"


def test_two_sites_on_one_free_host_do_not_link():
    items = [Item(str(n), text, cat, [("domain", registrable(h))]) for n, (h, text, cat) in enumerate(
        [("a.vercel.app", "Loan app asked a processing fee", "loan"), ("b.vercel.app", "Parcel held at customs", "courier")])]
    assert Linker().run(items)["links"] == []


HELPLINE = ("phone", "+919800000001")


def _words(seed, count):
    r = random.Random(seed)
    return ["".join(r.choice("abcdefghijklmnoprstuvwy") for _ in range(7)) for _ in range(count)]


def _unrelated(count):
    return [Item(f"u{n}", " ".join(_words(f"u{n}", 8)), "other") for n in range(count)]


def _large_set(per_story, seed=0):
    """Stories that share words in a chain, so neighbours sound a little alike and the ends not at all."""
    r, items, vocabulary = random.Random(seed), [], _words("stories", 70)
    for s in range(9):
        words = vocabulary[s * 6:s * 6 + 14]
        for n in range(per_story):
            items.append(Item(f"s{s}-{n}", " ".join(r.sample(words, 8)), "other", [HELPLINE]))
    return items


def test_a_shared_helpline_is_flagged_and_merges_nobody_in_a_large_set():
    from vestige.linking import _narrative_groups
    from vestige.text import Corpus
    items = _large_set(12)
    everyone = items + _unrelated(120)
    corpus = Corpus({i.id: i.text for i in everyone})
    groups, mixed = _narrative_groups([i.id for i in items], lambda a, b: corpus.sim(a, b) < 0.12)
    assert len(groups) == 1 and mixed > 0.65                      # the older test sees one connected story here
    out = Linker().run(everyone)
    flag = next(f for f in out["flagged_identifiers"] if f["value"] == HELPLINE[1])
    assert flag["holds_links"] and flag["complaints"] == len(items)
    assert max((c["size"] for c in out["campaigns"]), default=0) < len(items) / 4


def test_one_large_operation_keeps_its_own_number():
    r, words = random.Random(1), _words("one", 14)
    items = [Item(f"m{n}", " ".join(r.sample(words, 9)), "investment", [HELPLINE]) for n in range(60)]
    out = Linker().run(items + _unrelated(240))
    assert not out["flagged_identifiers"] and out["campaigns"][0]["size"] == 60


def test_loosely_similar_wording_does_not_release_a_flagged_contact():
    stories = {"a": "alpha beta gamma delta epsilon zeta", "b": "alpha beta gamma delta kappa lambda", "c": "sigma tau upsilon phi chi psi", "d": "red green blue white black grey"}
    out = Linker().run([Item(k, t, "other", [HELPLINE]) for k, t in stories.items()])
    link = next(l for l in out["links"] if (l["a"], l["b"]) == ("a", "b"))
    assert 0.5 <= link["narrative_similarity"] < 0.8 and link["status"] == "held"
