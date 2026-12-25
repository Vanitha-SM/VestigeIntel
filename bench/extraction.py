"""Extraction accuracy on messy complaint text, by language: rules alone and rules + local model.

    python -m bench.extraction                      # rules only
    python -m bench.extraction --model qwen3:4b     # also rules + an UNTRAINED model already in Ollama

    python -m bench.extraction --cases human-dev    # complaints written by people (see dataset/README.md)
    python -m bench.extraction --cases human-test   # the locked portion: totals only, and every run is logged

The "fixed" and "unseen" sentences are AI-generated. Human and AI text are never scored together.

Never downloads a model. If the requested model is not installed the run stops with an error.
A sentence the model fails to answer counts as "nothing proposed", and the number of failures is printed.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import yaml

from tools import dataset
from vestige import llm
from vestige.extract import Extractor, Indicator, ground, merge_proposals

FILES = {"fixed": "extraction_cases.yaml", "unseen": "extraction_cases_unseen.yaml"}
SCORED = {"upi", "phone", "whatsapp", "domain", "telegram", "instagram", "facebook", "bank_account", "email"}


def score(cases: list[dict], predict, merge_whatsapp: bool = False) -> dict:
    """merge_whatsapp: people label a number, not the app it was used on, so human text counts both as phone."""
    kind = (lambda t: "phone" if t == "whatsapp" else t) if merge_whatsapp else (lambda t: t)
    tp = fp = fn = roles = 0
    misses = []
    for c in cases:
        want = {tuple(w.split(":")[:2]): w.rsplit(":", 1)[1] for w in c["want"]}
        got = {(kind(i.type), i.normalized): i.role for i in predict(c["text"]) if i.type in SCORED and i.role != "reference"}
        hit = want.keys() & got.keys()
        tp, fp, fn = tp + len(hit), fp + len(got.keys() - want.keys()), fn + len(want.keys() - got.keys())
        # what matters for linking: the complainant's own details are recognised, and nobody else's are
        roles += sum((want[k] == "c") == (got[k] == "complainant") for k in hit)
        if want.keys() != got.keys():
            misses.append((c["text"], sorted(want.keys() - got.keys()), sorted(got.keys() - want.keys())))
    p, r = tp / max(1, tp + fp), tp / max(1, tp + fn)
    return {"precision": p, "recall": r, "f1": 2 * p * r / max(1e-9, p + r), "roles": roles / max(1, tp), "n": tp + fn, "misses": misses}


def with_model(rules: Extractor, model: str, failed: list[str], alone: bool = False):
    """Rules plus the model's grounded extras (or the model alone). A failed reply adds nothing and is counted in `failed`."""
    replies: dict[str, list[dict] | None] = {}

    def predict(text: str) -> list[Indicator]:
        if text not in replies:
            replies[text] = llm.propose_with(model, text)
            if replies[text] is None:
                failed.append(text)
        proposed = replies[text] or []
        found = [] if alone else rules.extract(text)
        return found + merge_proposals(found, ground(proposed, text)[0])
    return predict, replies


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="name of a model already installed in Ollama")
    ap.add_argument("--misses", action="store_true", help="list every sentence with a wrong or missing value")
    ap.add_argument("--cases", choices=[*FILES, *dataset.PORTIONS], default="unseen",
                    help="fixed: AI-generated, rules were corrected against it; unseen: AI-generated, not tuned on; "
                         "human-dev: for tuning; human-test: never tune on it; ai: AI text returned by writers")
    args = ap.parse_args()
    collected, locked = args.cases in dataset.PORTIONS, args.cases == "human-test"
    if locked and args.misses:
        raise SystemExit("--misses is not available for human-test: reading its mistakes is how a test set gets tuned on")
    data = dataset.load_cases(dataset.ROOT, args.cases) if collected else yaml.safe_load(
        (Path(__file__).parent / FILES[args.cases]).read_text(encoding="utf-8"))
    if not data:
        raise SystemExit(f"no {args.cases} complaints have been filed yet (see dataset/README.md)")
    rules, failed = Extractor(), []
    systems = {"rules": rules.extract}
    if args.model:
        if not llm.installed(args.model):
            raise SystemExit(f"{args.model} is not installed in the local Ollama (nothing is downloaded automatically)")
        combined, replies = with_model(rules, args.model, failed)
        alone, shared = with_model(rules, args.model, failed, alone=True)
        systems[f"rules + {args.model}"] = combined
        systems[f"{args.model} alone"] = lambda text: (shared.update({text: replies[text]}), alone(text))[1]   # same replies, asked once
    print(f"{'system':28}{'language':10}{'values':>7}{'prec':>7}{'recall':>8}{'F1':>7}{'role ok':>9}")
    results = {}
    for name, predict in systems.items():
        t0 = time.perf_counter()
        for lang, cases in data.items():
            s = score(cases, predict, merge_whatsapp=collected)
            results[f"{name} / {lang}"] = {k: round(s[k], 3) for k in ("precision", "recall", "f1", "roles", "n")}
            print(f"{name:28}{lang:10}{s['n']:7}{s['precision']:7.2f}{s['recall']:8.2f}{s['f1']:7.2f}{s['roles']:9.2f}")
            if args.misses:
                for text, missing, extra in s["misses"]:
                    print(f"    {ascii(text)[:110]}\n      missing {missing}  unexpected {extra}")
        print(f"{'':28}{sum(map(len, data.values()))} sentences in {time.perf_counter() - t0:.1f}s")
    if args.model:
        print(f"{args.model}: no usable reply on {len(failed)} of {sum(map(len, data.values()))} sentences")
    if locked:
        log_test_run(results)


def log_test_run(results: dict) -> None:
    """Every look at the locked portion is recorded, so repeated runs cannot pass as one."""
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True, cwd=Path(__file__).parent).stdout.strip()  # noqa: E731
    path = dataset.ROOT / "test_runs.jsonl"
    earlier = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "commit": git("rev-parse", "HEAD"),
             "uncommitted_changes": bool(git("status", "--porcelain")), "results": results}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"logged as human-test run {earlier + 1}" + ("; quote the first run after a change, not the best one" if earlier else ""))


if __name__ == "__main__":
    main()
