"""Extraction accuracy on hand-written messy sentences, by language: rules alone and rules + local model.

    python -m bench.extraction                      # rules only
    python -m bench.extraction --model qwen3:4b     # also rules + an UNTRAINED model already in Ollama

Never downloads a model. If the requested model is not installed or fails to answer, the run stops
with an error instead of reporting rules-only numbers under the model's name.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import yaml

from vestige import llm
from vestige.extract import Extractor, Indicator, ground

FILES = {"fixed": "extraction_cases.yaml", "unseen": "extraction_cases_unseen.yaml"}
SCORED = {"upi", "phone", "whatsapp", "domain", "telegram", "instagram", "facebook", "bank_account", "email"}


def score(cases: list[dict], predict) -> dict:
    tp = fp = fn = roles = 0
    misses = []
    for c in cases:
        want = {tuple(w.split(":")[:2]): w.rsplit(":", 1)[1] for w in c["want"]}
        got = {(i.type, i.normalized): i.role for i in predict(c["text"]) if i.type in SCORED and i.role != "reference"}
        hit = want.keys() & got.keys()
        tp, fp, fn = tp + len(hit), fp + len(got.keys() - want.keys()), fn + len(want.keys() - got.keys())
        # what matters for linking: the complainant's own details are recognised, and nobody else's are
        roles += sum((want[k] == "c") == (got[k] == "complainant") for k in hit)
        if want.keys() != got.keys():
            misses.append((c["text"], sorted(want.keys() - got.keys()), sorted(got.keys() - want.keys())))
    p, r = tp / max(1, tp + fp), tp / max(1, tp + fn)
    return {"precision": p, "recall": r, "f1": 2 * p * r / max(1e-9, p + r), "roles": roles / max(1, tp), "n": tp + fn, "misses": misses}


def with_model(rules: Extractor, model: str):
    def predict(text: str) -> list[Indicator]:
        proposed = llm.propose_with(model, text)
        if proposed is None:
            raise SystemExit(f"model {model} gave no usable answer; is it installed in Ollama? (nothing is downloaded automatically)")
        found = rules.extract(text)
        have = {(i.type, i.normalized) for i in found}
        return found + [i for i in ground(proposed, text)[0] if (i.type, i.normalized) not in have]
    return predict


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="name of a model already installed in Ollama")
    ap.add_argument("--misses", action="store_true", help="list every sentence with a wrong or missing value")
    ap.add_argument("--cases", choices=["fixed", "unseen"], default="unseen",
                    help="fixed: cases the rules were corrected against; unseen: written afterwards, not tuned on")
    args = ap.parse_args()
    data = yaml.safe_load((Path(__file__).parent / FILES[args.cases]).read_text(encoding="utf-8"))
    rules = Extractor()
    systems = {"rules": rules.extract}
    if args.model:
        systems[f"rules + {args.model}"] = with_model(rules, args.model)
    print(f"{'system':28}{'language':10}{'values':>7}{'prec':>7}{'recall':>8}{'F1':>7}{'role ok':>9}")
    for name, predict in systems.items():
        t0 = time.perf_counter()
        for lang, cases in data.items():
            s = score(cases, predict)
            print(f"{name:28}{lang:10}{s['n']:7}{s['precision']:7.2f}{s['recall']:8.2f}{s['f1']:7.2f}{s['roles']:9.2f}")
            if args.misses:
                for text, missing, extra in s["misses"]:
                    print(f"    {ascii(text)[:110]}\n      missing {missing}  unexpected {extra}")
        print(f"{'':28}{sum(map(len, data.values()))} sentences in {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
