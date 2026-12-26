"""Lightweight, dependency-free NLP: identifier masking, TF-IDF similarity, keyword classification.

Masking identifiers before comparing narratives means a reused script still matches after the
operation rotates its UPI IDs, phone numbers and domains.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from . import config

STOP = set("""a an the and or but to of in on at for from by with is was were are be been am i me my we our you your he she
they them his her their it its this that these those as so if then there here have has had do did done not no yes
also very just only into out up down over after before about again further once all any both each few more most other
some such own same than too can will would should could may might must shall naan nan en enoda ennoda oru antha intha
la le ku ka nu na pa da di sir madam mam please kindly rs inr rupees amount""".split())

MASKS = [
    (re.compile(r"(?:hxxps?|https?|upi)://\S+|www\.\S+", re.I), " ‹url› "),
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\b"), " ‹id› "),
    (re.compile(r"\b(?:[a-z0-9-]+(?:\[\.\]|\(dot\)|\.))+[a-z]{2,}\b", re.I), " ‹dom› "),
    (re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}"), " ‹phone› "),
    (re.compile(r"\b0x[a-f0-9]{40}\b|\bT[1-9A-HJ-NP-Za-km-z]{33}\b|\bbc1[a-z0-9]{25,59}\b", re.I), " ‹wallet› "),
    (re.compile(r"@\w+"), " ‹handle› "),
    (re.compile(r"\d[\d,.]*"), " ‹num› "),
]
TOKEN = re.compile(r"‹\w+›|[a-z\u0B80-\u0BFF][a-z\u0B80-\u0BFF']+", re.I)


def mask(text: str) -> str:
    t = text or ""
    for pat, rep in MASKS:
        t = pat.sub(rep, t)
    return re.sub(r"\s+", " ", t).strip().lower()


NAME = re.compile(r"(?<=[a-z0-9,›] )[A-Z][A-Za-z]{2,}\b(?:[ -][A-Z][A-Za-z]{2,}\b)*")


def names(text: str) -> set[str]:
    t = text or ""
    for pat, rep in MASKS:
        t = pat.sub(rep, t)
    return {w.lower() for m in NAME.findall(re.sub(r"\s+", " ", t)) for w in re.split(r"[ -]", m)}


def tokens(text: str) -> list[str]:
    toks = [t for t in TOKEN.findall(mask(text)) if t not in STOP and len(t) > 1]
    return toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]


class Corpus:
    """TF-IDF vectors over a set of documents with fast candidate-pair lookup."""

    def __init__(self, docs: dict[str, str]):
        self.ids = list(docs)
        toks = {k: tokens(v) for k, v in docs.items()}
        # plain words per document, and those written like a name or code (capitalised inside a sentence)
        self.terms = {k: {w for w in t if "_" not in w and "‹" not in w} for k, t in toks.items()}
        self.names = {k: names(v) for k, v in docs.items()}
        df = Counter()
        for t in toks.values():
            df.update(set(t))
        n = max(len(docs), 1)
        self.idf = {w: math.log((1 + n) / (1 + c)) + 1 for w, c in df.items()}
        self.max_df = max(2, int(0.25 * n))
        self.vec: dict[str, dict[str, float]] = {}
        for k, t in toks.items():
            tf = Counter(w for w in t if n < 20 or df[w] <= self.max_df)   # drop boilerplate on real-size corpora
            v = {w: (1 + math.log(c)) * self.idf[w] for w, c in tf.items()}
            norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
            self.vec[k] = {w: x / norm for w, x in v.items()}
        self.index: dict[str, list[str]] = defaultdict(list)
        for k, v in self.vec.items():
            for w in v:
                if df[w] <= self.max_df:
                    self.index[w].append(k)

    def sim(self, a: str, b: str) -> float:
        va, vb = self.vec.get(a, {}), self.vec.get(b, {})
        if len(va) > len(vb):
            va, vb = vb, va
        return sum(x * vb.get(w, 0.0) for w, x in va.items())

    def candidate_pairs(self, min_shared: int = 3) -> set[tuple[str, str]]:
        """Pairs sharing at least `min_shared` reasonably rare terms (avoids O(n^2) on big days)."""
        shared: Counter = Counter()
        for docs in self.index.values():
            if len(docs) > 200:
                continue
            for i in range(len(docs)):
                for j in range(i + 1, len(docs)):
                    a, b = docs[i], docs[j]
                    shared[(a, b) if a < b else (b, a)] += 1
        return {p for p, c in shared.items() if c >= min_shared}


def _found(keyword: str, low: str) -> bool:
    """Keywords match from the start of a word, so "emi" is not found in "premium". Endings stay open ("loanukku", "tasks"),
    except for very short words, where "pg" would match "pgs..." and "won" would match "wonder"."""
    end = r"(?![a-z0-9])" if len(keyword) <= 3 else ""
    return re.search(r"(?<![a-z0-9])" + re.escape(keyword.lower()) + end, low) is not None


def classify(text: str, kind: str = "fraud_types") -> dict:
    """Keyword-evidence classifier over config/categories.yaml. Returns best category with matched terms."""
    cats = config.load("categories").get(kind, [])
    low = (text or "").lower()
    best = None
    for c in cats:
        hits = [k for k in c.get("keywords", []) if k and _found(k, low)]
        if not hits:
            continue
        score = sum(1 + 0.3 * k.count(" ") for k in hits)
        if best is None or score > best["score"]:
            best = {"id": c["id"], "name": c["name"], "score": round(score, 2), "matched": hits}
    if best is None:
        fallback = cats[-1] if cats else {"id": "other", "name": "Other"}
        return {"id": fallback["id"], "name": fallback["name"], "score": 0.0, "matched": []}
    return best
