"""What happens to linking when an officer must confirm whose a detail is before it can link complaints?

    python -m bench.ownership

Same generated complaints and scores as bench.evaluate. The simulated officer is always right and sees one value at a time, most-shared first,
with every complaint that names it. Values named in a single complaint cannot link anything, so they are not counted as work.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from bench.evaluate import linking_scores, to_items
from vestige.extract import Extractor
from vestige.linking import Item, Linker
from vestige.synth import generate

SITE_TYPES = {"ip", "nameserver_set", "cert_fingerprint", "kit"}       # follow the domain they were found through
SEEDS = (7, 11, 23, 42, 99)


def gated(items: list[Item], confirmed: set[tuple], domains_need_it: bool) -> list[Item]:
    """Keep only confirmed values. Hosting facts stay only while their domain does."""
    def keep(i: tuple) -> bool:
        key = ("domain", i[2]) if i[0] in SITE_TYPES else i[:2]
        return key in confirmed or (key[0] == "domain" and not domains_need_it)
    return [Item(x.id, x.text, x.category, [i for i in x.identifiers if keep(i)]) for x in items]


def shared_values(items: list[Item], domains_need_it: bool) -> list[tuple]:
    n = Counter(i for x in items for i in set(x.identifiers) if i[0] not in SITE_TYPES and (domains_need_it or i[0] != "domain"))
    return [v for v, c in sorted(n.items(), key=lambda t: (-t[1], t[0])) if c > 1]


def main() -> None:
    ex, linker = Extractor(), Linker()
    table: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for seed in SEEDS:
        data = generate(seed)
        items, _ = to_items(data, ex, seed=seed)
        genuine = {("phone" if t == "whatsapp" else t, v) for c in data["complaints"] for t, v in c["truth"]}
        runs = [("today: no confirmation needed", items, 0)]
        for domains, label in ((False, "people's details need it"), (True, "every detail needs it")):
            order = shared_values(items, domains)
            for share in (0, 0.25, 0.5, 1):
                k = round(len(order) * share)
                runs.append((f"{label}: {share:.0%} reviewed", gated(items, set(order[:k]) & genuine, domains), k))
        for name, its, work in runs:
            out = linker.run(its)
            s = linking_scores(data, out["assignment"])
            for key in ("precision", "recall", "f1", "misplaced", "splits"):
                table[name][key].append(s[key])
            table[name]["decisions"].append(work)
            table[name]["linked"].append(sum(1 for c in out["campaigns"] for _ in c["members"]))
    rows = {n: {k: round(statistics.mean(v), 3) for k, v in m.items()} for n, m in table.items()}
    print(f"{'officer confirmation':42}{'decisions':>10}{'prec':>7}{'recall':>8}{'F1':>7}{'misplaced':>11}{'in campaigns':>14}")
    for n, m in rows.items():
        print(f"{n:42}{m['decisions']:10.0f}{m['precision']:7.3f}{m['recall']:8.3f}{m['f1']:7.3f}{m['misplaced']:11.1f}{m['linked']:14.1f}")
    print(f"Averages over {len(SEEDS)} generated sets of about {len(data['complaints'])} complaints")
    (Path(__file__).parent / "ownership_results.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
