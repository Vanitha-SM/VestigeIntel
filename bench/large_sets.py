"""Does linking hold up on larger files, where unrelated operations are mentioned beside the same innocent helpline and classifieds site?

    python -m bench.large_sets

Generated sets are joined into one file. Each keeps its own operations, websites and scripts; the helpline and the classifieds site are common to
all, as they would be in real life. Every detail counts as confirmed. Seeds 700-704 were not used to choose any setting: the limits in
config/linking.yaml (decoy) were set on seeds 800 and above.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

from bench.evaluate import linking_scores, to_items
from vestige import synth
from vestige.extract import Extractor
from vestige.linking import Linker

SEEDS = (700, 701, 702, 703, 704)


def one_set(seed: int, noise: int = 60) -> dict:
    """One generated set whose operations have names of their own, so two sets never share an operation."""
    names, plain = random.Random(f"stems{seed}"), synth.Operation

    def renamed(r, op_id, category, waves, size, stem, tlds, **k):
        return plain(r, op_id, category, waves, size, f"{synth._rand_word(names, 6)}-{synth._rand_word(names, 5)}", tlds, **k)
    synth.Operation = renamed
    try:
        data = synth.generate(seed, noise)
    finally:
        synth.Operation = plain
    for n, c in enumerate(data["complaints"]):
        c["complaint_id"], c["campaign"] = f"{seed}{n:05}", c["campaign"] and f"{seed}:{c['campaign']}"
    return data


def join(sets: list[dict]) -> dict:
    return {"complaints": [c for s in sets for c in s["complaints"]], "sites": {d: v for s in sets for d, v in s["sites"].items()}}


def main() -> None:
    sets, rows = [one_set(s, 95 if s == SEEDS[-1] else 60) for s in SEEDS], []
    print("Complaints  Precision  Recall     F1  Misplaced  Seconds")
    for k in (1, 2, 3, 5):
        data = join(sets[:k])
        items, _ = to_items(data, Extractor(), seed=1)
        t0 = time.perf_counter()
        out = Linker().run(items)
        s = {"complaints": len(items), "seconds": round(time.perf_counter() - t0, 2), **linking_scores(data, out["assignment"])}
        rows.append(s)
        print(f"{s['complaints']:10}  {s['precision']:9.3f}  {s['recall']:6.3f}  {s['f1']:5.3f}  {s['misplaced']:9}  {s['seconds']:7}")
    (Path(__file__).parent / "large_sets_results.json").write_text(json.dumps({"seeds": SEEDS, "rows": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
