"""Does the risk score tell made-up fraud pages from made-up honest ones?

    python -m bench.risk_pages            # every page, one line each, and a summary written to bench/risk_pages_results.json

The pages are in bench/risk_pages.yaml. All are AI-written and none copies a real site or the demo replicas. The scoring settings were chosen on
the "dev" pages. The "check" pages were written after that and scored once. The domain facts of each page (its age, for example) are typed in, so nothing is looked up.
A fraud page should be High or Critical. An honest page should be Low; Medium asks an officer to look and is counted separately.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import yaml

from vestige import page, payments, register, risk

HERE = Path(__file__).parent


def assess(case: dict) -> dict:
    """The app's own page reading, payment check and scoring, without a capture or a lookup."""
    domain = case["domain"]
    a = page.analyze(f"<html><head><title>{case['title']}</title></head><body>{case['html']}</body></html>", f"https://{domain}/") if case.get("html") else None
    named = (a or {}).get("posing_as") if "posing_as" in (a or {}) else (a or {}).get("gov_identity") or (a or {}).get("bank_identity")
    pay = payments.analyse(a, domain, case.get("qr", []), [], [], named or (a or {}).get("title"))
    age = case.get("age_days")
    summary = {"age_days": age, "privacy_protected": bool(case.get("private")), "ip": "203.0.113.9", "nameservers": ["ns1.example"], "tls_checked": True,
               "tls_cert_age_days": min(age, 40)} if age is not None else {}
    capture = {"requested_url": f"https://{domain}/", "final_url": f"https://{domain}/", "mode": "bench", "redirect_chain": "[]"} if a else None
    facts = risk.build_facts({"id": 0, "domain": domain}, capture, a, {"summary": summary}, register.domain_status(domain), register.lookalikes(domain),
                             pay["facts"], None, None, {}, [], {"checked": bool(pay.get("identifiers")), "repeated": []})
    facts["intel.prior_complaints"] = case.get("complaints", 1)
    return risk.score(facts)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", choices=["dev", "check"], help="only this set (nothing is written)")
    only = ap.parse_args().set
    cases, out = yaml.safe_load((HERE / "risk_pages.yaml").read_text(encoding="utf-8")), {}
    for part in [only] if only else list(cases):
        rows = []
        for c in cases[part]:
            s = assess(c)
            rows.append({"name": c["name"], "expected": c["expected"], "percent": s["percent"], "level": s["level"], "minimum": [f["id"] for f in s["floors"]]})
            print(f"{part:5} {c['expected']:6} {s['percent'] if s['percent'] is not None else '-':>5} {s['level']:12} {c['name']} | {' '.join(f['id'] for f in s['flags'])} | minimum {rows[-1]['minimum']}")
        count = {k: dict(Counter(r["level"] for r in rows if r["expected"] == k)) for k in ("fraud", "honest")}
        out[part] = {"levels": count, "pages": rows}
        print(part, count, "\n")
    if not only:
        (HERE / "risk_pages_results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
