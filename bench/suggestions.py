"""Rules against local models on two questions: which type is it, and whose detail is it?

    python -m bench.suggestions                                  # rules only, AI-generated development text
    python -m bench.suggestions --model qwen3:4b --model other   # also models already installed in Ollama (nothing is downloaded)
    python -m bench.suggestions --rows 72                        # a quicker look at the first rows

Limits for using a model are fixed in docs/MODEL_TEST_PLAN.md and checked here. A failed reply counts as wrong.
Development text is AI-generated, so a pass here is not proof for real complaints.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import random
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from tools.make_training_text import OUT, ROOT
from vestige import llm, page as pages, risk
from vestige.extract import Extractor
from vestige.lookalike import brand_match
from vestige.normalize import canonical

RESULTS = Path(__file__).parent / "suggestions_results.json"
LIMITS = {"types_gain": 0.10, "language_loss": 0.05, "missed_victim_cut": 1 / 3, "failed": 0.02, "seconds": 3.0}


def analysis_of(row: dict) -> dict | None:
    p = row["page"]
    if not p:
        return None
    form = "<form><input type='password' name='p'></form>" if p["password"] else ""
    return pages.analyze(f"<html><head><title>{html.escape(p['title'])}</title></head><body><p>{html.escape(p['text'])}</p>{form}</body></html>",
                         f"https://{p['domain']}/")


def owned(row: dict, ex: Extractor) -> list[dict]:
    """The labelled details that the rules found, with the rules' own answer. The model is asked about the same ones."""
    truth = {(d["type"], d["value"]): d["role"] for d in row["details"]}
    out = []
    for i in ex.extract(row["text"]):
        kind = "phone" if i.type == "whatsapp" else i.type
        if (role := truth.pop((kind, canonical(i.normalized)), None) or truth.pop((kind, i.normalized), None)):
            out.append({"shown": i.value, "truth": role, "rules": "victim" if i.role == "complainant" else "suspect"})
    return out


def rules_types(row: dict) -> dict:
    a = analysis_of(row)
    domain = row["page"]["domain"] if row["page"] else ""
    facts = {}
    if a:
        facts = {"page.credential_form": a.get("credential_form"), "page.gov_impersonation": a.get("gov_identity"),
                 "page.bank_impersonation": a.get("bank_identity"), "domain.lookalike_brand": (brand_match(domain) or {}).get("brand")}
    rec = risk.recommend_type(row["text"], a, domain, facts, {"percent": 0}, None)
    return {"fraud_type": rec["fraud_type"], "website_type": rec["website_type"] if a else None}


def interval(pairs: list[tuple[str, float]], n: int = 2000) -> tuple[float, float]:
    """95% interval of a mean difference. Whole templates are resampled, because rows from one template resemble each other."""
    groups = defaultdict(list)
    for template, x in pairs:
        groups[template].append(x)
    g, r, means = list(groups.values()), random.Random(1), []
    for _ in range(n):
        s = [x for grp in r.choices(g, k=len(g)) for x in grp]
        means.append(sum(s) / len(s))
    means.sort()
    return means[int(n * 0.025)], means[int(n * 0.975)]


def run(rows: list[dict], model: str | None) -> dict:
    """Answers for every row. `types` and `owners` hold None where the model gave no usable reply."""
    ex, out = Extractor(), {"types": [], "owners": [], "seconds": []}
    if model:
        llm.suggest_owners(model, "warm up", ["1"])          # loading the model is not part of the time per complaint
    for row in rows:
        items, spent = owned(row, ex), 0.0
        if model:
            a, t0 = analysis_of(row), time.perf_counter()
            types = llm.suggest_types(model, row["text"], a["title"] if a else None, a["text"] if a else None)
            owners = llm.suggest_owners(model, row["text"], [i["shown"] for i in items]) if items else []
            spent = time.perf_counter() - t0
        else:
            t0 = time.perf_counter()
            types, owners = rules_types(row), [i["rules"] for i in items]
            spent = time.perf_counter() - t0
        out["types"].append(types)
        out["owners"].append(owners)
        out["seconds"].append(spent)
    return out


def saved_run(rows: list[dict], model: str) -> dict:
    """Ask the model once per exact set of questions; the replies are kept so a later comparison uses the same ones."""
    asked = json.dumps([rows, llm.TYPES_PROMPT, llm.OWNERS_PROMPT, model], ensure_ascii=False)
    path = ROOT / "runs" / f"answers-{model.replace(':', '-').replace('/', '-')}-{hashlib.sha256(asked.encode()).hexdigest()[:12]}.json"
    if path.exists():
        print(f"{model}: using the saved replies in {path.name}")
        return json.loads(path.read_text(encoding="utf-8"))
    out = run(rows, model)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out), encoding="utf-8")
    return out


def summarise(rows: list[dict], ans: dict) -> dict:
    ex = Extractor()
    fraud = [bool(t) and t["fraud_type"] == r["fraud_type"] for r, t in zip(rows, ans["types"])]
    site = [bool(t) and t["website_type"] == r["page"]["website_type"] for r, t in zip(rows, ans["types"]) if r["page"]]
    c, by_lang, by_style = Counter(), defaultdict(Counter), defaultdict(Counter)
    for r, owners in zip(rows, ans["owners"]):
        items = owned(r, ex)
        for i, got in zip(items, owners if owners is not None else [None] * len(items)):
            kind = "victim" if i["truth"] == "victim" else "suspect"
            c[kind] += 1
            by_lang[r["language"]][kind] += 1
            by_style[r["style"]][kind] += 1
            if got != i["truth"]:
                c[f"{kind}_wrong"] += 1
                by_lang[r["language"]][f"{kind}_wrong"] += 1
                by_style[r["style"]][f"{kind}_wrong"] += 1
    failed = sum(t is None for t in ans["types"]) + sum(o is None for o in ans["owners"])
    asked = len(rows) + sum(bool(owned(r, ex)) for r in rows)

    def by(flags: list[bool], sel: list[dict], field: str) -> dict:
        return {g: round(sum(f for f, r in zip(flags, sel) if r[field] == g) / sum(r[field] == g for r in sel), 3) for g in sorted({r[field] for r in sel})}
    with_page = [r for r in rows if r["page"]]
    return {"rows": len(rows), "pages": len(with_page), "fraud_type": round(sum(fraud) / len(fraud), 3), "website_type": round(sum(site) / max(1, len(site)), 3),
            "fraud_by_style": by(fraud, rows, "style"), "website_by_style": by(site, with_page, "style"), "fraud_by_language": by(fraud, rows, "language"), "website_by_language": by(site, with_page, "language"),
            "victim_details": c["victim"], "victim_treated_as_suspect": c["victim_wrong"], "suspect_details": c["suspect"], "suspect_treated_as_victim": c["suspect_wrong"],
            "owners_by_style": {g: dict(v) for g, v in sorted(by_style.items())}, "owners_by_language": {g: dict(v) for g, v in by_lang.items()},
            "failed_replies": failed, "failed_share": round(failed / max(1, asked), 4),
            "seconds_typical": round(statistics.median(ans["seconds"]), 2), "seconds_slowest_5pct": round(sorted(ans["seconds"])[int(len(rows) * 0.95)], 2)}


def compare(rows: list[dict], rules: dict, model: dict) -> dict:
    """Where the model differs from the rules, and whether it passes the limits fixed before any run."""
    out = {}
    a, b = summarise(rows, rules), summarise(rows, model)
    usable = b["failed_share"] <= LIMITS["failed"] and b["seconds_typical"] < LIMITS["seconds"]
    for key in ("fraud_type", "website_type"):
        pick = lambda r, k=key: r["fraud_type"] if k == "fraud_type" else (r["page"] or {}).get("website_type")  # noqa: E731
        tpl = lambda r, k=key: r["template"] if k == "fraud_type" else r["page"]["template"]  # noqa: E731
        sel = [(r, x, y) for r, x, y in zip(rows, rules["types"], model["types"]) if pick(r)]
        right = [(tpl(r), (x or {}).get(key) == pick(r), (y or {}).get(key) == pick(r)) for r, x, y in sel]
        low, high = interval([(t, int(m) - int(k)) for t, k, m in right])
        langs = "fraud_by_language" if key == "fraud_type" else "website_by_language"
        worst = min(b[langs][g] - a[langs][g] for g in a[langs])
        gain = b[key] - a[key]
        out[key] = {"gain": round(gain, 3), "interval": [round(low, 3), round(high, 3)], "fixed": sum(m and not k for _, k, m in right),
                    "wrong_answers_added": sum(k and not m for _, k, m in right), "worst_language_change": round(worst, 3),
                    "passes": usable and gain >= LIMITS["types_gain"] and low > 0 and worst >= -LIMITS["language_loss"]}
    fewer = 1 - b["victim_treated_as_suspect"] / max(1, a["victim_treated_as_suspect"])
    out["owners"] = {"fewer_missed_victim_details": round(fewer, 3), "extra_suspect_details_lost": b["suspect_treated_as_victim"] - a["suspect_treated_as_victim"],
                     "passes": usable and fewer >= LIMITS["missed_victim_cut"] and b["suspect_treated_as_victim"] <= a["suspect_treated_as_victim"]}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", action="append", default=[], help="a model already installed in Ollama; repeat for more")
    ap.add_argument("--rows", type=int, default=0, help="only the first N rows")
    args = ap.parse_args()
    path = OUT / "dev.jsonl"
    if not path.exists():
        raise SystemExit("no development text yet: run  python -m tools.make_training_text")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()][:args.rows or None]
    for m in args.model:
        if not llm.installed(m):
            raise SystemExit(f"{m} is not installed in the local Ollama (nothing is downloaded automatically)")
    answers = {"rules": run(rows, None)}
    answers |= {m: saved_run(rows, m) for m in args.model}
    results = {"text": "AI-generated development templates", "rows": len(rows), "story_templates": len({r["template"] for r in rows}),
               "systems": {n: summarise(rows, a) for n, a in answers.items()},
               "against_rules": {n: compare(rows, answers["rules"], a) for n, a in answers.items() if n != "rules"}}
    always = Counter(r["fraud_type"] for r in rows).most_common(1)[0][1] / len(rows)
    print(f"{len(rows)} AI-generated complaints from {results['story_templates']} story templates; always giving one fraud type scores {always:.2f}")
    print(f"{'system':28}{'fraud':>7}{'website':>9}{'victim missed':>16}{'suspect lost':>15}{'failed':>8}{'sec':>7}{'slow 5%':>9}")
    for n, s in results["systems"].items():
        missed, lost = f"{s['victim_treated_as_suspect']}/{s['victim_details']}", f"{s['suspect_treated_as_victim']}/{s['suspect_details']}"
        print(f"{n:28}{s['fraud_type']:7.2f}{s['website_type']:9.2f}{missed:>16}{lost:>15}{s['failed_replies']:8}{s['seconds_typical']:7.2f}{s['seconds_slowest_5pct']:9.2f}")
    for n, s in results["systems"].items():
        print(f"  {n}: fraud by language {s['fraud_by_language']}; website {s['website_by_language']}; by wording {s['fraud_by_style']} / {s['website_by_style']}; victim details {s['owners_by_style']}")
    for n, c in results["against_rules"].items():
        for k, v in c.items():
            print(f"  {n} / {k}: {'PASSES' if v['passes'] else 'does not pass'} {({a: b for a, b in v.items() if a != 'passes'})}")
    RESULTS.write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
