"""Benchmark: extraction F1 and campaign-linking quality vs. two baselines on synthetic data.

    python -m bench.evaluate            # 5 seeds, prints a table, writes bench/results.json + docs/BENCHMARK.md

Baselines:
  connected-component : any shared identifier of any type joins complaints
  infrastructure-only : only domain / IP / nameservers / certificate join complaints
The application code never reads ground truth; only this script does.
"""
from __future__ import annotations

import json
import random
import statistics
import sys
import time
from collections import defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vestige.extract import Extractor  # noqa: E402
from vestige.linking import (Item, Linker, baseline_connected_components, baseline_identifier_components,  # noqa: E402
                             baseline_infrastructure_only)
from vestige.synth import generate  # noqa: E402
from vestige.text import classify  # noqa: E402

LINK_TYPES = {"upi", "bank_account", "crypto_wallet", "payment_link", "phone", "whatsapp", "email",
              "telegram", "instagram", "facebook", "domain"}


def to_items(data: dict, extractor: Extractor, capture_rate: float = 0.85, seed: int = 0) -> tuple[list[Item], dict]:
    r = random.Random(seed)
    items, extracted = [], {}
    captured = {d for d in data["sites"] if r.random() < capture_rate}
    for c in data["complaints"]:
        inds = [i for i in extractor.extract(c["narrative"]) if i.role not in ("complainant", "reference")]
        extracted[c["complaint_id"]] = inds
        ids = []
        for i in inds:
            if i.type not in LINK_TYPES:
                continue
            t = "phone" if i.type == "whatsapp" else i.type
            ids.append((t, i.normalized))
            if t == "domain" and i.normalized in captured:
                s = data["sites"][i.normalized]
                d = i.normalized
                ids += [("ip", s["ip"], d), ("nameserver_set", s["ns"], d), ("cert_fingerprint", s["cert"], d), ("kit", s["kit"], d)]
        items.append(Item(c["complaint_id"], c["narrative"], classify(c["narrative"])["id"], sorted(set(ids))))
    return items, extracted


def extraction_scores(data: dict, extracted: dict) -> dict:
    tp = fp = fn = 0
    for c in data["complaints"]:
        truth = {("phone" if t == "whatsapp" else t, v) for t, v in c["truth"]}
        got = {("phone" if i.type == "whatsapp" else i.type, i.normalized) for i in extracted[c["complaint_id"]]
               if i.type in ("upi", "phone", "whatsapp", "domain", "telegram", "bank_account")
               and i.role not in ("complainant", "reference")}
        tp += len(truth & got)
        fp += len(got - truth)
        fn += len(truth - got)
    p = tp / max(1, tp + fp)
    rc = tp / max(1, tp + fn)
    return {"precision": p, "recall": rc, "f1": 2 * p * rc / max(1e-9, p + rc)}


def linking_scores(data: dict, assignment: dict[str, int]) -> dict:
    truth = {c["complaint_id"]: (c["campaign"] or "noise:" + c["complaint_id"]) for c in data["complaints"]}
    ids = list(truth)
    pred = {cid: assignment.get(cid, "single:" + cid) for cid in ids}
    tp = fp = fn = 0
    for a, b in combinations(ids, 2):
        same_t, same_p = truth[a] == truth[b], pred[a] == pred[b]
        tp += same_t and same_p
        fp += (not same_t) and same_p
        fn += same_t and (not same_p)
    clusters = defaultdict(set)
    members = defaultdict(list)
    for cid, p in pred.items():
        clusters[p].add(truth[cid])
        members[p].append(truth[cid])
    false_merges = sum(1 for groups in clusters.values() if len(groups) > 1)
    # complaints sitting in a multi-complaint cluster dominated by a different operation (or by noise)
    misplaced = 0
    for p, ts in members.items():
        if len(ts) > 1:
            top = max(set(ts), key=ts.count)
            misplaced += sum(1 for t in ts if t != top)
    by_truth = defaultdict(set)
    for cid in ids:
        if not truth[cid].startswith("noise:"):
            by_truth[truth[cid]].add(pred[cid])
    splits = sum(len(v) - 1 for v in by_truth.values())
    p = tp / max(1, tp + fp)
    r = tp / max(1, tp + fn)
    return {"precision": p, "recall": r, "f1": 2 * p * r / max(1e-9, p + r), "false_merges": false_merges,
            "misplaced": misplaced, "splits": splits}


def _ablation(mutator) -> Linker:
    import copy
    from vestige import config
    cfg = copy.deepcopy(config.load("linking"))
    mutator(cfg)
    return Linker(cfg)


def _no_decoy(cfg):
    cfg["decoy"]["min_complaints"] = 10 ** 9


def _no_rotation(cfg):
    for k in ("kit_exact", "kit_near", "method", "lookalike_sibling"):
        cfg["evidence"][k]["weight"] = 0.0


def _no_specificity(cfg):
    cfg["specificity"]["known_legit_weight"] = cfg["evidence"]["phone"]["weight"]
    cfg["specificity"]["common_infra_weight"] = cfg["evidence"]["ip"]["weight"]


def main(seeds=(7, 11, 23, 42, 99)) -> dict:
    ex = Extractor()
    linker = Linker()
    ablations = {
        "  ablation: without decoy hold": _ablation(_no_decoy),
        "  ablation: without kit/method/look-alike": _ablation(_no_rotation),
        "  ablation: without specificity weighting": _ablation(_no_specificity),
    }
    results = defaultdict(lambda: defaultdict(list))
    extraction = defaultdict(list)
    timing = []
    for seed in seeds:
        data = generate(seed)
        items, extracted = to_items(data, ex, seed=seed)
        for k, v in extraction_scores(data, extracted).items():
            extraction[k].append(v)
        t0 = time.perf_counter()
        out = linker.run(items)
        timing.append(time.perf_counter() - t0)
        systems = {
            "Vestige (tiered, decoy-aware)": out["assignment"],
            "Connected-component baseline": baseline_connected_components(items),
            "Identifier-only CC baseline": baseline_identifier_components(items),
            "Infrastructure-only baseline": baseline_infrastructure_only(items),
        }
        for name, lk in ablations.items():
            systems[name] = lk.run(items)["assignment"]
        for name, assign in systems.items():
            for k, v in linking_scores(data, assign).items():
                results[name][k].append(v)
        results["Vestige (tiered, decoy-aware)"]["held_bridges"].append(out["stats"]["held"])
        results["Vestige (tiered, decoy-aware)"]["flagged_identifiers"].append(out["stats"]["flagged_identifiers"])
    summary = {
        "seeds": list(seeds), "complaints_per_seed": len(data["complaints"]),
        "extraction": {k: round(statistics.mean(v), 3) for k, v in extraction.items()},
        "linking": {name: {k: round(statistics.mean(v), 3) for k, v in m.items()} for name, m in results.items()},
        "linking_seconds_mean": round(statistics.mean(timing), 3),
    }
    out_dir = ROOT / "bench"
    (out_dir / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _print(summary)
    return summary


def _print(s: dict) -> None:
    print(f"Seeds {s['seeds']}  ~{s['complaints_per_seed']} complaints each")
    e = s["extraction"]
    print(f"Extraction  P={e['precision']:.3f}  R={e['recall']:.3f}  F1={e['f1']:.3f}")
    print(f"{'System':42} {'Prec':>6} {'Rec':>6} {'F1':>6} {'MixedClusters':>13} {'Misplaced':>9} {'Splits':>7}")
    for name, m in s["linking"].items():
        print(f"{name:42} {m['precision']:6.3f} {m['recall']:6.3f} {m['f1']:6.3f} {m['false_merges']:13.1f} {m['misplaced']:9.1f} {m['splits']:7.1f}")
    v = s["linking"]["Vestige (tiered, decoy-aware)"]
    print(f"Held bridges/seed {v.get('held_bridges', 0):.1f}  flagged identifiers/seed {v.get('flagged_identifiers', 0):.1f}  linking time {s['linking_seconds_mean']}s")


if __name__ == "__main__":
    main()
