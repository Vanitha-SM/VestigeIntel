"""Does asking the ranked question first help more than asking in random order?

    python -m bench.questions            # held-out seeds
    python -m bench.questions --dev      # development seeds (use these when changing the ranking)

A simulated officer answers from ground truth, always correctly. Every policy draws from the same open
questions and the list is rebuilt after each answer. Policies:
  ranked          usefulness order from vestige/questions.py
  most complaints question touching the most complaints first (a simple non-random rule)
  random          mean over several random orders
"""
from __future__ import annotations

import json
import os
import random
import statistics
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from bench.evaluate import linking_scores, to_items
from vestige.extract import Extractor
from vestige.linking import Linker, Overrides
from vestige.questions import apply_answer, open_questions, rank_questions
from vestige.synth import generate

DEV_SEEDS = (7, 11, 23, 42, 99)
TEST_SEEDS = tuple(range(400, 420))      # 300-319 were used once, before the name/code rule was added
BUDGETS = (0, 1, 2, 3, 5, 10)
RANDOM_ORDERS = 10


def oracle(question: dict, truth: dict[str, str]) -> str:
    if question["kind"] == "identifier":
        return "same" if len({truth[m] for m in question["members"]}) == 1 else "different"
    left, right = (Counter(truth[m] for m in g).most_common(1)[0][0] for g in question["groups"])
    return "same" if left == right else "different"


def run_seed(seed: int) -> dict:
    data = generate(seed)
    items, _ = to_items(data, Extractor(), seed=seed)
    truth = {c["complaint_id"]: c["campaign"] or "noise:" + c["complaint_id"] for c in data["complaints"]}
    category = {it.id: it.category for it in items}
    linker, ids = Linker(), [it.id for it in items]
    evidence, flagged, corpus = linker.gather(items, Overrides())

    def f1(ov: Overrides) -> float:
        comps = linker.decide(evidence, flagged, ov, ids, corpus.sim)["components"]
        return linking_scores(data, {m: i for i, c in enumerate(comps) for m in c})["f1"]

    def play(pick) -> list[float]:
        ov, curve = Overrides(), []
        for step in range(max(BUDGETS) + 1):
            if step in BUDGETS:
                curve.append(f1(ov))
            q = pick(ov)
            if q is not None:
                ov = apply_answer(ov, q, oracle(q, truth))
        return curve

    def pool(ov: Overrides) -> list[dict]:
        return open_questions(linker, evidence, flagged, ov, ids, corpus)[0]

    def ranked(ov: Overrides) -> dict | None:
        qs = rank_questions(linker, evidence, flagged, ov, ids, corpus, category)
        return qs[0] if qs else None

    def largest(ov: Overrides) -> dict | None:
        return max(pool(ov), key=lambda q: (len(q["members"]), q["id"]), default=None)

    randoms = []
    for order in range(RANDOM_ORDERS):
        r = random.Random(seed * 1000 + order)
        randoms.append(play(lambda ov: r.choice(p) if (p := pool(ov)) else None))
    return {"seed": seed, "open": len(pool(Overrides())), "ranked": play(ranked), "most complaints": play(largest),
            "random": [statistics.mean(c) for c in zip(*randoms)]}


def main(seeds: tuple[int, ...]) -> dict:
    with ProcessPoolExecutor(max_workers=max(2, min(10, (os.cpu_count() or 4) // 2))) as ex:
        rows = list(ex.map(run_seed, seeds))
    print(f"{len(seeds)} seeds {seeds[0]}..{seeds[-1]}; open questions per dataset: {statistics.mean(r['open'] for r in rows):.1f}")
    print(f"{'F1 after N answers':20}" + "".join(f"{b:>8}" for b in BUDGETS))
    curves = {}
    for policy in ("ranked", "most complaints", "random"):
        curves[policy] = [round(statistics.mean(c), 3) for c in zip(*(r[policy] for r in rows))]
        print(f"{policy:20}" + "".join(f"{v:8.3f}" for v in curves[policy]))
    k = BUDGETS.index(3)
    wins = sum(r["ranked"][k] > r["random"][k] + 1e-9 for r in rows)
    losses = sum(r["ranked"][k] < r["random"][k] - 1e-9 for r in rows)
    print(f"After 3 answers ranked beats random on {wins}/{len(rows)} datasets, loses on {losses}")
    return {"seeds": list(seeds), "budgets": list(BUDGETS), "f1": curves, "wins_at_3": wins, "losses_at_3": losses,
            "open_questions": round(statistics.mean(r["open"] for r in rows), 1)}


if __name__ == "__main__":
    dev = "--dev" in sys.argv
    result = main(DEV_SEEDS if dev else TEST_SEEDS)
    if not dev:
        (Path(__file__).parent / "questions_results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
