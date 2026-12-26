"""Would holding links that rest on a widely shared page help, and would it wrongly hold a real operation's links?

    python -m bench.shared_pages

An experiment only: the app's linking does not use this rule. The rule, the data and the measures below were written and committed before the
first run, and are not to be adjusted afterwards. The seeds were not used by any earlier benchmark.

THE HOLD RULE is the one the app already applies to shared phones and websites, with the same thresholds from config/linking.yaml:
  1. A page fingerprint is flagged when at least decoy.min_complaints complaints reach it, through at least two different websites, and those
     complaints fall into two or more groups that tell clearly different stories.
  2. A similar-page match is flagged when either of its two fingerprints is.
  3. A link that rests only on flagged evidence is held for an officer, unless its complaints are already joined by other evidence or their
     wording is alike (decoy.corroborating_similarity). Nothing is dropped, and links with other support are not touched.

THE DATA: the usual generated complaints, plus one large operation of 120 complaints over 8 websites with unrelated names, whose only constant is
its own page. Two versions: it tells one story, or it runs two kinds of scam (40% of complaints). Each captured site has a home page, an inner page
or both. One ready-made page is added to 0, 5, 10, 20 or 40% of all sites, the large operation's included; a higher level keeps the sites of the
lower one. As in the other linking sections, every detail counts as confirmed.

THE MEASURES: pairwise precision, recall and F1; false merges (groups that mix operations); wrong links left active; officer reviews (open questions
of any kind; one answer settles one page); and for the large operation: how often its own page is flagged, its true links held only because of a
flagged page, and the number of groups it ends up in. "Reviewed" adds an officer who answers every page question, always correctly.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import statistics
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from bench.evaluate import linking_scores, to_items
from bench.questions import oracle
from vestige.extract import Extractor
from vestige.linking import Item, Linker, Overrides, _narrative_groups
from vestige.questions import apply_answer, open_questions
from vestige.synth import Operation, _compose, _rand_word, _surface_phone, _surface_url, generate

SEEDS = tuple(range(600, 620))
SHARES = (0.0, 0.05, 0.10, 0.20, 0.40)
STORIES = {"one story": None, "two stories": "task_job"}
BIG, BIG_SIZE, BIG_SITES = "OP-LARGE", 120, 8
STOCK_PAGE = hashlib.sha256(b"ready-made page").hexdigest()[:16]


class HoldSharedPages(Linker):
    """The app's linker plus the hold rule above."""

    def gather(self, items, ov, ip_domain_count=None):
        evidence, flagged, corpus = super().gather(items, ov, ip_domain_count)
        dec, by_id = self.cfg["decoy"], {it.id: it for it in items}

        def clearly_different(a: str, b: str) -> bool:                  # same test as Linker.gather uses for phones and websites
            s = corpus.sim(a, b)
            return s < dec["clearly_different_similarity"] or (by_id[a].category != by_id[b].category and s < dec["different_category_similarity"])

        reach, sites = defaultdict(set), defaultdict(set)
        for it in items:
            for i in it.identifiers:
                if i[0] == "kit":
                    reach[i[1]].add(it.id)
                    sites[i[1]].add(i[2])
        shared = {v for v, m in reach.items() if len(m) >= dec["min_complaints"] and len(sites[v]) >= 2
                  and len(_narrative_groups(sorted(m), clearly_different)) >= 2}
        for evs in evidence.values():
            for e in evs:
                if e["type"] in ("kit_exact", "kit_near") and shared & set(e["value"].split("~")):
                    e["flagged"] = True
                    flagged.setdefault(f'{e["type"]}:{e["value"]}', {"type": e["type"], "value": e["value"]})
        return evidence, flagged, corpus


def add_large_operation(data: dict, seed: int, second_story: str | None) -> None:
    r = random.Random(f"large{seed}")
    op = Operation(r, BIG, "investment", BIG_SITES, BIG_SIZE, "large-op", ["in"], extra_category=second_story)
    for n in range(BIG_SIZE):
        w = n % BIG_SITES
        wave = op.waves[w]
        if n < BIG_SITES:
            wave["domain"] = f"{_rand_word(r, 6)}-{_rand_word(r, 5)}.{r.choice(['in', 'com', 'xyz', 'site'])}"
            wave["telegram"] = f"{_rand_word(r, 7)}_{_rand_word(r, 4)}"
            data["sites"][wave["domain"]] = {"ip": wave["ip"], "ns": wave["ns"], "cert": wave["cert"], "kit": wave["kit"], "operation": BIG}
        cat = second_story if second_story and r.random() < 0.4 else "investment"
        mentions = []
        if r.random() < 0.6:
            mentions.append(f"they sent the link {_surface_url(r, wave['domain'], r.choice(['login', 'invest', 'pay', 'home']))}")
        mentions += [f"I paid to UPI id {u}" for u in wave["upi"] if r.random() < 0.5]
        if r.random() < 0.45:
            mentions.append(f"they called me from {_surface_phone(r, wave['phone'])}")
        if r.random() < 0.35:
            mentions.append(f"the telegram channel was @{wave['telegram']}")
        data["complaints"].append({"complaint_id": f"LARGE-{n:03}", "campaign": BIG, "category": cat, "narrative": _compose(r, cat, op.script, mentions)})


def pages_of(sites: dict, seed: int, share: float) -> dict[str, set[str]]:
    r, out = random.Random(f"pages{seed}"), {}
    for domain, site in sites.items():
        inner = hashlib.sha256(f"{site['operation'] or domain}:{seed}:inner".encode()).hexdigest()[:16]
        out[domain] = {p for p in (site["kit"], inner) if r.random() < 0.7} or {site["kit"]}
        if r.random() < share:
            out[domain].add(STOCK_PAGE)
    return out


def with_pages(items: list[Item], pages: dict[str, set[str]]) -> list[Item]:
    return [Item(it.id, it.text, it.category, sorted({i for i in it.identifiers if i[0] != "kit"}
            | {("kit", k, i[2]) for i in it.identifiers if i[0] == "kit" for k in pages[i[2]]})) for it in items]


def measure(linker: Linker, data: dict, items: list[Item], own_pages: set[str]) -> dict[str, dict]:
    truth = {c["complaint_id"]: c["campaign"] or "noise:" + c["complaint_id"] for c in data["complaints"]}
    ids = [it.id for it in items]
    evidence, flagged, corpus = linker.gather(items, Overrides())

    def state(ov: Overrides) -> dict:
        questions, now = open_questions(linker, evidence, flagged, ov, ids, corpus)
        group = {m: i for i, c in enumerate(now["components"]) for m in c}
        used = [l for l in now["links"] if l["status"] == "active" and (l["tier"] != "weak" or l.get("confirmed"))]
        held = [l for l in now["links"] if l["status"] == "held" and l["rests_on"] == "flag" and any(e["type"].startswith("kit_") and e["flagged"] for e in l["evs"])]
        s = linking_scores(data, group)
        page_questions = [q for q in questions if q["type"].startswith("kit_")]
        return {**{k: s[k] for k in ("precision", "recall", "f1", "false_merges", "misplaced")},
                "wrong_active_links": sum(truth[l["a"]] != truth[l["b"]] for l in used), "reviews": len(questions), "page_reviews": len(page_questions),
                "held_by_page": len(held), "held_by_page_true": sum(truth[l["a"]] == truth[l["b"]] for l in held),
                "large_page_flagged": int(any(own_pages & set(f["value"].split("~")) for k, f in flagged.items() if k.startswith("kit_"))),
                "large_links_held": sum(truth[l["a"]] == truth[l["b"]] == BIG for l in held), "large_groups": len({group[i] for i in ids if truth[i] == BIG}),
                "_ask": page_questions}

    first, ov = state(Overrides()), Overrides()
    now, answered = first, 0
    while now["_ask"]:
        ov = apply_answer(ov, now["_ask"][0], oracle(now["_ask"][0], truth))
        now, answered = state(ov), answered + 1
    now["page_reviews"] = answered
    return {"first": {k: v for k, v in first.items() if k != "_ask"}, "reviewed": {k: v for k, v in now.items() if k != "_ask"}}


def run_seed(seed: int) -> list[dict]:
    rows = []
    for story, second in STORIES.items():
        data = generate(seed)
        add_large_operation(data, seed, second)
        items, _ = to_items(data, Extractor(), seed=seed)
        for share in SHARES:
            pages = pages_of(data["sites"], seed, share)
            own = {p for d, s in data["sites"].items() if s["operation"] == BIG for p in pages[d]} - {STOCK_PAGE}
            paged = with_pages(items, pages)
            for name, linker in (("without", Linker()), ("with", HoldSharedPages())):
                for when, m in measure(linker, data, paged, own).items():
                    if name == "with" or when == "first":
                        rows.append({"seed": seed, "story": story, "share": share, "safeguard": name if when == "first" else "with, reviewed", **m})
    return rows


def main() -> None:
    with ProcessPoolExecutor(max_workers=max(2, min(8, (os.cpu_count() or 4) // 2))) as ex:
        rows = [r for part in ex.map(run_seed, SEEDS) for r in part]
    measures = [k for k in rows[0] if k not in ("seed", "story", "share", "safeguard")]
    mean = []
    for story in STORIES:
        print(f"\nLarge operation tells {story}; mean of {len(SEEDS)} seeds {SEEDS[0]}..{SEEDS[-1]}")
        print(f"{'pages':>6} {'safeguard':16}{'prec':>7}{'recall':>8}{'F1':>7}{'merges':>8}{'mispl':>7}{'wrong':>8}{'reviews':>9}{'(page)':>8}{'held':>8}{'(true)':>8} | {'flagged':>8}{'held':>8}{'groups':>8}")
        for share in SHARES:
            for name in ("without", "with", "with, reviewed"):
                sel = [r for r in rows if (r["story"], r["share"], r["safeguard"]) == (story, share, name)]
                m = {k: statistics.mean(r[k] for r in sel) for k in measures}
                mean.append({"story": story, "share": share, "safeguard": name, **{k: round(v, 3) for k, v in m.items()}})
                print(f"{share:6.0%} {name:16}{m['precision']:7.3f}{m['recall']:8.3f}{m['f1']:7.3f}{m['false_merges']:8.2f}{m['misplaced']:7.1f}{m['wrong_active_links']:8.1f}{m['reviews']:9.1f}"
                      f"{m['page_reviews']:8.2f}{m['held_by_page']:8.1f}{m['held_by_page_true']:8.1f} | {sum(r['large_page_flagged'] for r in sel):5}/{len(sel)}{m['large_links_held']:8.1f}{m['large_groups']:8.1f}")
    (Path(__file__).parent / "shared_pages_results.json").write_text(json.dumps({"seeds": SEEDS, "mean": mean, "rows": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
