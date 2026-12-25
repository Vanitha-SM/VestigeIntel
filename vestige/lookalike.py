"""Look-alike / typosquat / TLD-variant detection against protected brands and known domains."""
from __future__ import annotations

from . import config
from .extract import registrable

HOMOGLYPHS = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "@": "a",
                            "$": "s", "|": "l", "!": "i", "ı": "i", "і": "i", "о": "o", "а": "a", "е": "e",
                            "р": "p", "с": "c", "ѕ": "s", "у": "y", "х": "x"})


def label_and_tld(domain: str) -> tuple[str, str]:
    d = registrable(domain)
    label, _, tld = d.partition(".")
    return label, tld


def skeleton(label: str) -> str:
    s = label.lower().translate(HOMOGLYPHS).replace("rn", "m").replace("vv", "w").replace("-", "")
    return s.replace("l", "i")


def levenshtein(a: str, b: str, cap: int = 3) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = i
        for jdx, cb in enumerate(b, 1):
            cur.append(min(prev[jdx] + 1, cur[jdx - 1] + 1, prev[jdx - 1] + (ca != cb)))
            best = min(best, cur[-1])
        if best > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def is_transposition(a: str, b: str) -> bool:
    if len(a) != len(b) or a == b:
        return False
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]


def compare(candidate: str, reference: str) -> str | None:
    """Return the look-alike method if `candidate` imitates `reference`, else None."""
    c, r = registrable(candidate), registrable(reference)
    if c == r:
        return None
    cl, ct = label_and_tld(c)
    rl, rt = label_and_tld(r)
    if cl == rl and ct != rt:
        return f"TLD variation (.{rt} → .{ct})"
    if is_transposition(cl, rl):
        return "character transposition"
    if skeleton(cl) == skeleton(rl):
        return "homoglyph substitution"
    if len(rl) >= 5:
        d = levenshtein(cl, rl, 2)
        if d <= (1 if len(rl) < 8 else 2):
            return f"typosquat (edit distance {d})"
    return None


def brand_match(domain: str) -> dict | None:
    """Detect imitation of a protected brand (config/known_legit.yaml: protected_brands)."""
    brands = config.known().get("protected_brands", {})
    d = registrable(domain)
    label, _ = label_and_tld(d)
    sk = skeleton(label)
    for brand, officials in brands.items():
        if d in officials:
            return None
    for brand, officials in brands.items():
        for off in officials:
            m = compare(d, off)
            if m:
                return {"brand": brand, "official": off, "method": m}
        b = brand.lower()
        parts = [p for p in label.replace("_", "-").split("-") if p]
        if len(b) >= 3 and (b in parts or (len(b) >= 5 and b in label)):
            return {"brand": brand, "official": officials[0], "method": "brand name inside domain label"}
        if len(b) >= 3 and any(skeleton(p) == skeleton(b) and p != b for p in parts):
            return {"brand": brand, "official": officials[0], "method": "homoglyph of brand inside label"}
        if len(b) >= 5 and skeleton(b) in sk and b not in label:
            return {"brand": brand, "official": officials[0], "method": "homoglyph of brand inside label"}
    return None


def siblings(domains: list[str]) -> list[tuple[str, str, str]]:
    """Pairs of observed domains that are look-alikes of each other (rotated campaign domains)."""
    ds = sorted(set(registrable(d) for d in domains if d))
    out = []
    for i in range(len(ds)):
        li, _ = label_and_tld(ds[i])
        for j in range(i + 1, len(ds)):
            lj, _ = label_and_tld(ds[j])
            if abs(len(li) - len(lj)) > 2 or len(li) < 6:
                continue
            m = compare(ds[i], ds[j])
            if m:
                out.append((ds[i], ds[j], m))
    return out
