"""Kit DNA: a text-free fingerprint of how a page is BUILT, so a kit survives domain/identifier rotation.

Features (text removed, identifiers removed):
  * tag-path shingles with attribute names (layout skeleton)
  * CSS class names
  * form field names (the data the kit collects)
  * script/style asset file names (not hosts)
  * favicon file name
Combined into a 64-bit SimHash; similarity = 1 - Hamming/64.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from urllib.parse import urlsplit


def _h64(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=8).digest(), "big")


def simhash(features: Counter) -> int:
    v = [0] * 64
    for feat, w in features.items():
        h = _h64(feat)
        for i in range(64):
            v[i] += w if (h >> i) & 1 else -w
    return sum(1 << i for i in range(64) if v[i] > 0)


def _asset_name(u: str) -> str:
    name = urlsplit(u).path.rsplit("/", 1)[-1].lower()
    return re.sub(r"[.-][0-9a-f]{6,}(?=\.)|\?.*$", "", name)  # strip cache-busting hashes


MIN_FEATURES = 25   # pages with less structure than this (stubs, parking, CAPTCHA walls) are not fingerprinted


def fingerprint(analysis: dict) -> dict:
    feats: Counter = Counter()
    for s in analysis.get("_structure", []):
        feats["t:" + s] += 1
    for c in analysis.get("_classes", []):
        feats["c:" + re.sub(r"\d+", "#", c.lower())] += 2
    for f in analysis.get("_fields", []):
        feats["f:" + re.sub(r"\d+", "#", f.lower())] += 4
    assets = sorted({_asset_name(u) for u in analysis.get("scripts", []) + analysis.get("styles", []) if _asset_name(u)})
    for a in assets:
        feats["a:" + a] += 4
    if analysis.get("favicon"):
        feats["i:" + _asset_name(analysis["favicon"])] += 3
    if sum(feats.values()) < MIN_FEATURES:
        return {"simhash": None, "features": sum(feats.values()), "note": "too little page structure to fingerprint"}
    sh = simhash(feats)
    return {"simhash": "%016x" % sh, "features": sum(feats.values()), "assets": assets[:20],
            "form_signature": sorted(set(analysis.get("_fields", [])))[:30]}


def similarity(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return 1 - bin(int(a, 16) ^ int(b, 16)).count("1") / 64
