"""Build AI-GENERATED training and development complaints from the templates in training/.

    python -m tools.make_training_text            # writes training/generated/train.jsonl and dev.jsonl

The two files use different template files, so no development sentence is a filled-in copy of a training one.
Same seed and templates, same output. Nothing here comes from a real complaint or from the human writers' workbooks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

import yaml

from tools.dataset import _invent
from vestige.extract import canonical, norm_phone

ROOT = Path(__file__).resolve().parents[1] / "training"
OUT = ROOT / "generated"
SIZES = {"train": 3000, "dev": 432}
LANGUAGES = ("english", "tanglish", "tamil")
NAMES = "Aarav Meena Kiran Divya Rahul Sneha Imran Joseph Kavitha Vikram Nisha Suresh".split()
BRANDS = "Zenvora Marudham Kestrel Ponnari Oakline Velora Trinetra Bluefern Navika Sundara Ambrook Tarani".split()
FILLER = {
    "english": ["Please help me get it back.", "I am attaching screenshots.", "I am very worried.", "Kindly take action.", "This happened last week."],
    "tanglish": ["Please help pannunga.", "Screenshot attach panniruken.", "Romba kashtama irukku.", "Pona vaaram nadandhadhu."],
    "tamil": ["தயவுசெய்து உதவுங்கள்.", "திரைப்பதிவை இணைத்துள்ளேன்.", "மிகவும் கவலையாக உள்ளது.", "கடந்த வாரம் நடந்தது."],
}
KIND = {"phone": ("P", "phone"), "upi": ("U", "upi"), "account": ("A", "bank_account"), "email": ("E", "email"), "telegram": ("T", "telegram")}


def templates(split: str) -> dict:
    """{"varied": ..., "plain": ...}: unusual scenarios that avoid the obvious words, and the ordinary wording most people use."""
    varied, plain = (yaml.safe_load((ROOT / f"{name}_{split}.yaml").read_text(encoding="utf-8")) for name in ("templates", "plain"))
    pages = {w: {"fraud": p["fraud"], "texts": plain["pages"][w]} for w, p in varied["pages"].items()}
    details = {role: {**varied["details"][role], **plain["details"].get(role, {})} for role in varied["details"] if role != "both"}
    return {"varied": varied, "plain": {"stories": plain["stories"], "pages": pages, "details": {**details, "both": varied["details"]["both"]}}}


def _written(kind: str, value: str, r: random.Random) -> str:
    """People write phone numbers in several ways."""
    if kind != "phone":
        return value
    return r.choice([value, value, f"{value[:5]} {value[5:]}", f"+91 {value}", f"{value[:3]}-{value[3:6]}-{value[6:]}"])


def _messy(text: str, r: random.Random) -> str:
    """Small typing habits. Values are safe: only spaces, letter case at sentence starts and sentence ends change."""
    if r.random() < 0.25:
        text = re.sub(r"(^|\. )([A-Z])(?=[a-z ])", lambda m: m[1] + m[2].lower(), text)
    if r.random() < 0.2:
        text = re.sub(r"\.(?= )", r.choice([",", " ", ".."]), text)
    return text.replace(". ", ".\n", 1) if r.random() < 0.1 else text


def _row(sets: dict, split: str, language: str, fraud: str, r: random.Random) -> dict:
    style = r.choice(["plain", "varied"])
    t = sets[style]
    stories = t["stories"][fraud][language]
    n = r.randrange(len(stories))
    slots = {"amt": r.choice(["4,500", "12000", "38,000", "75000", "1,20,000", "2.4 lakh"]), "days": str(r.randint(3, 45)),
             "name": r.choice(NAMES), "brand": r.choice(BRANDS)}
    page = None
    if (kinds := [w for w, p in t["pages"].items() if fraud in p["fraud"]]) and r.random() < 0.6:
        w = r.choice(kinds)
        i = r.randrange(len(t["pages"][w]["texts"]))
        title, body = t["pages"][w]["texts"][i].format(brand=r.choice(BRANDS)).split(" | ", 1)
        page = {"website_type": w, "template": f"{style}/{w}/{i}", "title": title, "password": "[password]" in body, "text": body.replace("[password]", "").strip(),
                "domain": _invent("W", r)}

    details: list[dict] = []
    lines: list[str] = []

    def fill(template: str, role: str | None = None) -> str:
        def value(m: re.Match) -> str:
            kind, _, side = m[1].partition("_")
            if kind == "web":
                return page["domain"] if page else _invent("W", r)
            v = _invent(KIND[kind][0], r)
            details.append({"type": KIND[kind][1], "value": norm_phone(v) if kind == "phone" else canonical(v.lower()),
                            "role": {"s": "suspect", "v": "victim"}.get(side) or role})
            return _written(kind, v, r)
        return re.sub(r"\{((?:phone|upi|account|email|telegram|web)(?:_[sv])?)\}", value, template).format(**slots)

    if page:
        lines.append(fill(r.choice(t["details"]["suspect"]["web"][language])))
    if r.random() < 0.3:
        lines.append(fill(r.choice(t["details"]["both"][language])))
    for role, most in (("suspect", 2), ("victim", 2)):
        pool = {k: v for k, v in t["details"][role].items() if k != "web"}
        for kind in r.sample(sorted(pool), k=min(len(pool), r.randint(0, most))):
            lines.append(fill(r.choice(pool[kind][language]), role))
    r.shuffle(lines)
    story = stories[n].format(**slots)
    parts = [story, *lines] if r.random() < 0.75 else [*lines, story]
    if r.random() < 0.5:
        parts.append(r.choice(FILLER[language]))
    return {"source": "AI-generated", "split": split, "language": language, "style": style, "template": f"{style}/{fraud}/{language}/{n}", "text": _messy(" ".join(parts), r),
            "fraud_type": fraud, "page": page, "details": details}


def generate(split: str, size: int, seed: int = 20261225) -> list[dict]:
    """Every fraud type and language equally often."""
    t, r = templates(split), random.Random(f"{seed}-{split}")
    cells = [(f, lang) for f in t["varied"]["stories"] for lang in LANGUAGES]
    rows = [_row(t, split, lang, f, r) for i in range(size) for f, lang in [cells[i % len(cells)]]]
    r.shuffle(rows)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261225)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for split, size in SIZES.items():
        body = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in generate(split, size, args.seed)).encode("utf-8")
        (OUT / f"{split}.jsonl").write_bytes(body)
        print(f"{split}: {size} AI-generated complaints, sha256 {hashlib.sha256(body).hexdigest()[:16]}")


if __name__ == "__main__":
    main()
