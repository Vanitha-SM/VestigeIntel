"""Does linking hold up when a website is captured on more than one page?

    python -m bench.site_pages

bench.evaluate gives every site one fingerprint, so it cannot show this. Here each captured site has a home page and an inner page (both from the
operation's own kit), captured in random order, and sometimes only one of the two. In the harder case, part of ALL sites, unrelated ones included,
also use one ready-made checkout page. "Last page only" is how the app worked before 26 December 2026. Same generated complaints and scores as
bench.evaluate; the linker and its settings are not tuned on this.
"""
from __future__ import annotations

import hashlib
import random
import statistics

from bench.evaluate import linking_scores, to_items
from vestige.extract import Extractor
from vestige.linking import Item, Linker
from vestige.synth import generate

SEEDS = (7, 11, 23, 42, 99)
STOCK_PAGE = hashlib.sha256(b"ready-made checkout").hexdigest()[:16]


def pages_of(sites: dict, seed: int, stock_share: float) -> dict[str, list[str]]:
    """Fingerprints of each site's captured pages, in the order they were captured."""
    r, out = random.Random(f"pages{seed}"), {}
    for domain, site in sites.items():
        inner = hashlib.sha256(f"{site['operation'] or domain}:{seed}:inner".encode()).hexdigest()[:16]
        pages = [p for p in (site["kit"], inner) if r.random() < 0.7] or [site["kit"]]
        if r.random() < stock_share:
            pages.append(STOCK_PAGE)
        r.shuffle(pages)
        out[domain] = pages
    return out


def with_pages(items: list[Item], pages: dict[str, list[str]], last_only: bool) -> list[Item]:
    out = []
    for it in items:
        ids = [i for i in it.identifiers if i[0] != "kit"]
        for _, _, domain in (i for i in it.identifiers if i[0] == "kit"):
            ids += [("kit", k, domain) for k in (pages[domain][-1:] if last_only else pages[domain])]
        out.append(Item(it.id, it.text, it.category, sorted(set(ids))))
    return out


def main() -> None:
    ex, linker = Extractor(), Linker()
    print(f"{'mean of ' + str(len(SEEDS)) + ' seeds':44}{'prec':>7}{'recall':>8}{'F1':>7}{'misplaced':>11}{'splits':>8}{'strong':>8}")
    for share, label in ((0.0, "own pages only"), (0.2, "20% of sites share a stock page")):
        for last_only in (True, False):
            rows = []
            for seed in SEEDS:
                data = generate(seed)
                items, _ = to_items(data, ex, seed=seed)
                out = linker.run(with_pages(items, pages_of(data["sites"], seed, share), last_only))
                rows.append({**linking_scores(data, out["assignment"]), "strong": sum(l["tier"] == "strong" and l["status"] == "active" for l in out["links"])})
            m = {k: statistics.mean(r[k] for r in rows) for k in rows[0]}
            name = f"{label}, {'last page only' if last_only else 'every page'}"
            print(f"{name:52}"[:52].ljust(44) + f"{m['precision']:7.3f}{m['recall']:8.3f}{m['f1']:7.3f}{m['misplaced']:11.1f}{m['splits']:8.1f}{m['strong']:8.1f}")


if __name__ == "__main__":
    main()
