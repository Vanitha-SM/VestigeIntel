"""Does asking the ranked question first help more than asking in random order?

    python -m bench.questions            # held-out seeds (run once per change; never tune on them)
    python -m bench.questions --dev      # development seeds (use these when changing the ranking)

A simulated officer answers from ground truth, always correctly. Every policy draws from the same open
questions and the list is rebuilt after each answer. Policies:
  ranked          usefulness order from vestige/questions.py
  most complaints question touching the most complaints first (a simple non-random rule)
  random          mean over several random orders

Each policy is played twice. "not the same" about a shared phone or website can mean:
  shared     it may no longer link complaints on its own (what the button does)
  excluded   it is ignored everywhere (the separate "Decoy" button, and the only meaning before this change)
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
from vestige.questions import answers_for, apply_answer, open_questions, rank_questions
from vestige.synth import generate

DEV_SEEDS = (7, 11, 23, 42, 99)
TEST_SEEDS = tuple(range(500, 520))      # 300-319 and 400-419 were each used once for earlier versions
BUDGETS = (0, 1, 2, 3, 5, 10)
RANDOM_ORDERS = 10
POLICIES = ("ranked", "most complaints", "random")
METRICS = {"f1": "F1", "precision": "Precision", "recall": "Recall", "false_merges": "Groups mixing operations", "misplaced": "Misplaced complaints"}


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

    def measure(ov: Overrides) -> list[float]:
        comps = linker.decide(evidence, flagged, ov, ids, corpus.sim)["components"]
        scores = linking_scores(data, {m: i for i, c in enumerate(comps) for m in c})
        return [scores[k] for k in METRICS]

    def play(pick, meaning: str) -> list[list[float]]:
        ov, curve = Overrides(), []
        for step in range(max(BUDGETS) + 1):
            if step in BUDGETS:
                curve.append(measure(ov))
            q = pick(ov)
            if q is not None:
                answer = oracle(q, truth)
                if answer == "different" and meaning == "excluded" and "exclude" in answers_for(q):
                    answer = "exclude"
                ov = apply_answer(ov, q, answer)
        return curve

    def pool(ov: Overrides) -> list[dict]:
        return open_questions(linker, evidence, flagged, ov, ids, corpus)[0]

    def ranked(ov: Overrides) -> dict | None:
        qs = rank_questions(linker, evidence, flagged, ov, ids, corpus, category)
        return qs[0] if qs else None

    def largest(ov: Overrides) -> dict | None:
        return max(pool(ov), key=lambda q: (len(q["members"]), q["id"]), default=None)

    def average(runs: list[list[list[float]]]) -> list[list[float]]:
        return [[statistics.mean(v) for v in zip(*step)] for step in zip(*runs)]

    curves = {}
    for meaning in ("shared", "excluded"):
        randoms = []
        for order in range(RANDOM_ORDERS):
            r = random.Random(seed * 1000 + order)
            randoms.append(play(lambda ov: r.choice(p) if (p := pool(ov)) else None, meaning))
        curves[meaning] = {"ranked": play(ranked, meaning), "most complaints": play(largest, meaning), "random": average(randoms)}
    return {"seed": seed, "open": len(pool(Overrides())), "curves": curves}


def main(seeds: tuple[int, ...]) -> dict:
    with ProcessPoolExecutor(max_workers=max(2, min(12, (os.cpu_count() or 4) // 2))) as ex:
        rows = list(ex.map(run_seed, seeds))
    print(f"{len(seeds)} seeds {seeds[0]}..{seeds[-1]}; open questions per dataset: {statistics.mean(r['open'] for r in rows):.1f}")
    out = {"seeds": list(seeds), "budgets": list(BUDGETS), "per_seed": rows, "mean": {}, "first_ranked_answer_hurts": {}}
    for meaning in ("shared", "excluded"):
        print(f"\n'Not the same' = {meaning}")
        for mi, (metric, label) in enumerate(METRICS.items()):
            print(f"  {label + ' after N answers':42}" + "".join(f"{b:>8}" for b in BUDGETS))
            for policy in POLICIES:
                mean = [statistics.mean(r["curves"][meaning][policy][b][mi] for r in rows) for b in range(len(BUDGETS))]
                out["mean"][f"{meaning}/{policy}/{metric}"] = [round(v, 3) for v in mean]
                print(f"    {policy:40}" + "".join(f"{v:8.3f}" for v in mean))
        hurt = sum(r["curves"][meaning]["ranked"][1][0] < r["curves"][meaning]["ranked"][0][0] - 1e-9 for r in rows)
        out["first_ranked_answer_hurts"][meaning] = hurt
        print(f"  first ranked answer lowers F1 on {hurt}/{len(rows)} datasets")
    return out


if __name__ == "__main__":
    dev = "--dev" in sys.argv
    result = main(DEV_SEEDS if dev else TEST_SEEDS)
    if not dev:
        (Path(__file__).parent / "questions_results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
