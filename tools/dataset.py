"""Collect complaints written by people, with invented details only, and keep a test portion apart.

    python tools/dataset.py pack --writers 6                 # one workbook per writer in dataset/private/packs/
    python tools/dataset.py rebuild                          # rewrite blank workbooks after a layout change; same writers and split
    python tools/dataset.py check returned/W01.xlsx          # check a returned workbook and file its rows
    python tools/dataset.py check returned/W01.xlsx --reviewed 4,9   # file flagged rows a person has looked at
    python tools/dataset.py status                           # how much there is, by portion and language

Every identifier is issued by this tool, so writers never type a real one. Whole writers are put in the
test portion, at random, before anyone writes. Text an AI wrote or helped with is filed separately and is
never part of the dev or test portion. The checks here deliberately do not use vestige.extract: if they did,
sentences the rules cannot read would be flagged and "corrected", which would make the test set too easy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import secrets
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1] / "dataset" / "private"
LANGUAGES = ("English", "Tanglish", "Tamil")
SOURCES = {"I wrote it myself": "human", "AI helped me": "ai-assisted", "AI wrote it": "ai-generated"}
PORTIONS = ("human-dev", "human-test", "ai")
COLUMNS = ("No.", "Language", "Story", "Complaint", "Fraudster's details (codes)", "Your own details (codes)", "How was it written?",
           "Fraud type", "Website type (only if there is a website)")
_types = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "categories.yaml").read_text(encoding="utf-8"))
FRAUD_TYPES = {t["name"]: t["id"] for t in _types["fraud_types"]}
WEBSITE_TYPES = {t["name"]: t["id"] for t in _types["website_types"]}         # the 21 types of requirement (k)
# code letter -> (type used in scoring, what the writer sees, how many each writer gets)
KINDS = {"P": ("phone", "Phone / WhatsApp number", 24), "U": ("upi", "UPI ID", 16), "A": ("bank_account", "Bank account number", 8),
         "W": ("domain", "Website", 12), "E": ("email", "Email", 6), "T": ("telegram", "Telegram name", 5),
         "I": ("instagram", "Instagram name", 5), "F": ("facebook", "Facebook page name", 4),
         "R": ("reference", "Transaction / order number (belongs to nobody, never list it)", 6)}
WORDS = ("amber basil cedar delta ember fable grove hazel indigo jasper kite lotus maple nectar opal pearl quartz river sable "
         "tulip umber velvet willow zephyr").split()
PSPS = ("ybl", "ibl", "axl", "okaxis", "okhdfcbank", "okicici", "oksbi", "paytm")
WEB_ENDINGS = ("com", "in", "xyz", "top", "online", "shop", "site", "co.in")
KNOWN_PLATFORMS = {"t.me", "instagram.com", "facebook.com", "fb.com", "wa.me", "whatsapp.com", "telegram.me", "youtube.com", "google.com"}
INSTRUCTIONS = """HOW TO WRITE THE COMPLAINTS

Thank you. Imagine you, a friend or a relative lost money to an online fraud. Write what you would type in a police complaint.

1. Go to the sheet "Write here". One row is one complaint. Write in any language you are comfortable in: English, Tanglish (Tamil in English letters) or Tamil script.
2. Write the way you really type: short or long, spelling mistakes, mixed words, no neat formatting. 1 to 8 sentences is fine.
3. When you need a phone number, UPI ID, website and so on, take one from the sheet "Your details". Never use a real one, not even your own.
4. You may write it messily, as people do: 98400 12345, 9 8 4 0 0 ..., name at ybl, name (at) ybl, "site dot in". Do not change the digits or letters themselves.
5. Say in the complaint whose detail it is, in your own words ("his number", "from my account").
6. In the last columns, type the CODES of what you used, separated by commas. Example: fraudster's details P3, U1 and your own details P4.
7. If two or more complaints are about the same fraud gang, give them the same letter under "Story" and reuse some of the gang's details. Otherwise leave it empty.
8. "How was it written?": please be honest. If an AI tool wrote or helped with a row, say so. Those rows are still useful, but they are kept separately.
9. Write the complaint first. Then choose the "Fraud type" that fits best from the list. If a website is part of the story, choose a "Website type" too, otherwise leave that empty. If you are unsure, choose the "other" or "undetermined" type. Do not change your complaint to match a type name.
10. At least {need} of your {rows} complaints should include one of your own details (the victim's), for example the number you were called on or the account you paid from. Take it from "Your details" like the others, and list its code under "Your own details".

PLEASE DO NOT
- copy a real complaint, a news story or a message somebody sent you
- write names, addresses, Aadhaar, PAN or card numbers of real people
- call, message, pay or visit any detail in this file: they were made up at random, but a number could belong to someone by chance
- look at other writers' files

Different kinds of fraud help: fake job, loan app, investment group, fake customer care, parcel, rent, online shopping, police or bank impersonation, prize, blackmail.
There is no example complaint here on purpose, so that everyone writes in their own style."""


# ---------------------------------------------------------------- registry
def load_registry(root: Path) -> dict:
    p = root / "registry.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"writers": {}, "files": {}}


def save_registry(root: Path, reg: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "registry.json").write_text(json.dumps(reg, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- packs
def _digits(r: random.Random, n: int, first: str) -> str:
    return r.choice(first) + "".join(r.choice("0123456789") for _ in range(n - 1))


def _invent(kind: str, r: random.Random) -> str:
    a, b, n = r.choice(WORDS), r.choice(WORDS), _digits(r, 4, "123456789")
    return {"P": lambda: _digits(r, 10, "6789"), "U": lambda: f"{a}.{b}{n}@{r.choice(PSPS)}", "A": lambda: _digits(r, r.choice((11, 12, 14)), "123456789"),
            "W": lambda: f"{a}-{b}{n}.{r.choice(WEB_ENDINGS)}", "E": lambda: f"{a}.{b}{n}@gmail.com", "T": lambda: f"{a}_{b}{n}",
            "I": lambda: f"{a}.{b}{n}", "F": lambda: f"{a}{b}{n}", "R": lambda: _digits(r, 12, "123456789")}[kind]()


def make_packs(root: Path, writers: int, rows: int = 30, r: random.Random | None = None) -> list[Path]:
    """Create workbooks for new writers. About a third of them (at least one of two or more) become test writers."""
    r = r or secrets.SystemRandom()
    reg = load_registry(root)
    used = {v for w in reg["writers"].values() for v in w["issued"].values()}
    first = len(reg["writers"]) + 1
    names = [f"W{i:02d}" for i in range(first, first + writers)]
    test = set(r.sample(names, max(1, round(writers / 3)) if writers > 1 else 0))
    out = []
    for name in names:
        issued = {}
        for letter, (_, _, count) in KINDS.items():
            for i in range(1, count + 1):
                while (v := _invent(letter, r)) in used:
                    pass
                used.add(v)
                issued[f"{letter}{i}"] = v
        reg["writers"][name] = {"portion": "human-test" if name in test else "human-dev", "issued": issued}
        out.append(_workbook(root / "packs" / f"{name}.xlsx", name, issued, rows))
    save_registry(root, reg)
    return out


def rebuild_packs(root: Path, rows: int = 30) -> list[Path]:
    """Write every issued workbook again in the current layout. Writers, portions and issued details stay as registered."""
    writers = load_registry(root)["writers"]
    paths = {name: root / "packs" / f"{name}.xlsx" for name in writers}
    for path in paths.values():
        if path.exists():
            wb = load_workbook(path, read_only=True)
            written = any(c not in (None, "") for row in wb["Write here"].iter_rows(min_row=2, min_col=2, values_only=True) for c in row)
            wb.close()                                  # a read-only workbook keeps its file open, which blocks changes on Windows
            if written:
                raise SystemExit(f"{path.name} has writing in it; nothing was rebuilt")
    return [_workbook(paths[name], name, w["issued"], rows) for name, w in writers.items()]


def _workbook(path: Path, writer: str, issued: dict[str, str], rows: int) -> Path:
    wb = Workbook()
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    info = wb.active
    info.title = "Read first"
    info.column_dimensions["A"].width = 120
    for line in [f"Writer code: {writer} (please do not write your name anywhere)", ""] + INSTRUCTIONS.format(need=round(rows * 0.9), rows=rows).splitlines():
        info.append([line])
        info.cell(info.max_row, 1).alignment = Alignment(wrap_text=True, vertical="top")
    write = wb.create_sheet("Write here")
    write.append(COLUMNS)
    for i in range(1, rows + 1):
        write.append([i])
    for col, width in zip("ABCDEFGHI", (6, 13, 8, 90, 26, 26, 22, 36, 40)):
        write.column_dimensions[col].width = width
    for row in write.iter_rows(min_row=2, max_row=rows + 1):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.number_format = "@" if c.column > 1 else "0"
        write.row_dimensions[row[0].row].height = 75
    for col, options in (("B", LANGUAGES), ("G", SOURCES)):
        dv = DataValidation(type="list", formula1='"' + ",".join(options) + '"', allow_blank=True, showErrorMessage=True)
        write.add_data_validation(dv)
        dv.add(f"{col}2:{col}{rows + 1}")
    details = wb.create_sheet("Your details")
    types = wb.create_sheet("Types")                    # these lists are too long to store inside a dropdown
    types.append(["Fraud type", "Website type"])
    for n, (col, target, options) in enumerate((("A", "H", FRAUD_TYPES), ("B", "I", WEBSITE_TYPES)), start=1):
        for i, name in enumerate(options, start=2):
            types.cell(i, n).value = name
        types.column_dimensions[col].width = 46
        dv = DataValidation(type="list", formula1=f"Types!${col}$2:${col}${len(options) + 1}", allow_blank=True, showErrorMessage=True)
        write.add_data_validation(dv)
        dv.add(f"{target}2:{target}{rows + 1}")
    details.append(["Code", "Kind", "Value"])
    for code, value in issued.items():
        details.append([code, KINDS[code[0]][1], value])
        details.cell(details.max_row, 3).number_format = "@"
    for col, width in zip("ABC", (8, 62, 40)):
        details.column_dimensions[col].width = width
    for ws in (write, details, types):
        ws.freeze_panes = "A2"
        for c in ws[1]:
            c.font, c.fill = head, fill
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


# ---------------------------------------------------------------- checks
def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(str(unicodedata.digit(c)) if unicodedata.category(c) == "Nd" else c for c in text)
    text = re.sub(r"\s*[\[({]\s*(?:at|@)\s*[\])}]\s*|\s+@\s*", "@", text)
    text = re.sub(r"\s*[\[({]\s*(?:dot|\.)\s*[\])}]\s*|(?<=\w)\s+dot\s+(?=\w)", ".", text)
    return re.sub(r"(?<=\d)[\s-]+(?=\d)", "", text)


def unissued(text: str, issued: dict[str, str]) -> list[str]:
    """Things in the text that look like a contact, account or ID but were not issued to this writer."""
    rest = _plain(text)
    for v in sorted((_plain(v) for v in issued.values()), key=len, reverse=True):
        rest = rest.replace(v, " ")
    found = re.findall(r"\d{9,}", rest)
    found += re.findall(r"[\w.+-]*@[\w.-]+", rest)
    found += [d for d in re.findall(r"\b[a-z0-9-]+\.(?:com|in|net|org|xyz|top|online|shop|site|app|info|co)\b", rest) if d not in KNOWN_PLATFORMS]
    found += re.findall(r"\b[a-z]{5}\d{4}[a-z]\b", rest)           # PAN format
    return sorted({f for f in found if f})


def _codes(cell: object) -> list[str]:
    return [c.upper() for c in re.split(r"[\s,;/]+", str(cell or "").strip()) if c]


def check(root: Path, path: Path, reviewed: set[int] = frozenset()) -> dict:
    """Validate one returned workbook. Files good rows; returns {'filed', 'errors', 'review'} for the coordinator."""
    reg = load_registry(root)
    wb = load_workbook(path, read_only=True, data_only=True)
    m = re.search(r"\bW\d{2,}\b", str(wb["Read first"]["A1"].value or ""))
    if not m or m.group(0) not in reg["writers"]:
        wb.close()
        raise SystemExit(f"{path.name}: writer code is missing or was not issued by this tool")
    writer = m.group(0)
    info = reg["writers"][writer]
    issued, errors, review, seen = info["issued"], [], [], {}
    filed: dict[str, list[dict]] = {p: [] for p in PORTIONS}
    for row in wb["Write here"].iter_rows(min_row=2, max_col=len(COLUMNS), values_only=True):
        no, language, story, text, theirs, own, how, fraud, site = (*row, *[None] * (len(COLUMNS) - len(row)))
        text = str(text or "").strip()
        if not text:
            continue
        try:
            no = int(no)
        except (TypeError, ValueError):
            errors.append(f"row {no!r}: the number in the first column was changed")
            continue
        s, c = _codes(theirs), _codes(own)
        bad = []
        if language not in LANGUAGES:
            bad.append("choose a language")
        if how not in SOURCES:
            bad.append("choose how it was written")
        if fraud not in FRAUD_TYPES:
            bad.append("choose a fraud type from the list")
        if site and site not in WEBSITE_TYPES:
            bad.append("choose the website type from the list")
        if not site and any(x[0] == "W" for x in s):
            bad.append("choose a website type, because one of the fraudster's websites is used")
        if unknown := [x for x in s + c if x not in issued or x[0] == "R"]:
            bad.append(f"these codes are not usable: {', '.join(unknown)}")
        if both := set(s) & set(c):
            bad.append(f"listed as both the fraudster's and the writer's: {', '.join(sorted(both))}")
        if (key := re.sub(r"\W+", "", text.lower())) in seen:
            bad.append(f"same text as row {seen[key]}")
        seen.setdefault(key, no)
        if bad:
            errors.append(f"row {no}: " + "; ".join(bad))
            continue
        flags = [f"not from the issued list: {', '.join(x)}"] if (x := unissued(text, issued)) else []
        plain = _plain(text)
        if missing := [x for x in s + c if _plain(issued[x]) not in plain]:
            flags.append(f"code listed but its value is not plainly in the text: {', '.join(missing)}")
        if unlisted := [k for k, v in issued.items() if k[0] != "R" and k not in s + c and _plain(v) in plain]:
            flags.append(f"value used but its code is not listed: {', '.join(unlisted)}")
        if site and not any(x[0] == "W" for x in s):
            flags.append("website type chosen but no website of the fraudster is listed")
        tamil = bool(re.search(r"[\u0B80-\u0BFF]", text))
        if tamil != (language == "Tamil"):
            flags.append(f"marked {language} but the script does not match")
        if flags and no not in reviewed:
            review.append(f"row {no}: " + "; ".join(flags))
            continue
        source = SOURCES[how]
        want = [f"{KINDS[x[0]][0]}:{_answer(x, issued[x])}:{role}" for role, codes in (("s", s), ("c", c)) for x in dict.fromkeys(codes)]
        filed[info["portion"] if source == "human" else "ai"].append(
            {"id": f"{writer}-{no:03d}", "writer": writer, "source": source, "language": language.lower(),
             "story": f"{writer}-{str(story).strip().upper()}" if str(story or "").strip() else "", "text": text, "want": want,
             "fraud_type": FRAUD_TYPES[fraud], "website_type": WEBSITE_TYPES.get(site, "")})
    wb.close()
    for portion, items in filed.items():
        target = root / "accepted" / portion / f"{writer}.jsonl"
        name = f"{portion}/{writer}.jsonl"
        if not items:
            target.unlink(missing_ok=True)             # this tool's own output from an earlier check
            reg["files"].pop(name, None)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        body = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode()
        target.write_bytes(body)
        reg["files"][name] = hashlib.sha256(body).hexdigest()
    save_registry(root, reg)
    return {"writer": writer, "filed": {p: len(v) for p, v in filed.items()}, "errors": errors, "review": review}


def _answer(code: str, value: str) -> str:
    return "+91" + value if code[0] == "P" else value.lower()


# ---------------------------------------------------------------- reading
def load_cases(root: Path, portion: str) -> dict[str, list[dict]]:
    """Filed rows of one portion by language. Stops if a file was edited after it was checked."""
    if portion not in PORTIONS:
        raise ValueError(f"portion must be one of: {', '.join(PORTIONS)}")
    out: dict[str, list[dict]] = {}
    for name, digest in sorted(load_registry(root)["files"].items()):
        if not name.startswith(portion + "/"):
            continue
        body = (root / "accepted" / name).read_bytes()
        if hashlib.sha256(body).hexdigest() != digest:
            raise SystemExit(f"{name} was changed after it was checked; run the check again on the writer's workbook")
        for line in body.decode("utf-8").splitlines():
            c = json.loads(line)
            out.setdefault(c["language"], []).append(c)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Human-written complaint dataset (see dataset/README.md)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--writers", type=int, required=True)
    p.add_argument("--rows", type=int, default=30)
    b = sub.add_parser("rebuild")
    b.add_argument("--rows", type=int, default=30)
    c = sub.add_parser("check")
    c.add_argument("file", type=Path)
    c.add_argument("--reviewed", default="", help="row numbers a person has looked at and accepts, e.g. 4,9")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "pack":
        for path in make_packs(ROOT, a.writers, a.rows):
            print(path)
    elif a.cmd == "rebuild":
        for path in rebuild_packs(ROOT, a.rows):
            print(path)
    elif a.cmd == "check":
        r = check(ROOT, a.file, {int(x) for x in re.findall(r"\d+", a.reviewed)})
        print(f"{r['writer']}: filed {sum(r['filed'].values())} complaints ({r['filed']['ai']} of them AI text, kept apart)")
        for title, rows in (("Must be fixed by the writer", r["errors"]), ("Please look, then pass --reviewed with the row numbers", r["review"])):
            if rows:
                print(f"{title}:\n  " + "\n  ".join(rows))
    else:
        reg = load_registry(ROOT)
        print("writers:", dict(Counter(w["portion"] for w in reg["writers"].values())))
        for portion in PORTIONS:
            cases = load_cases(ROOT, portion)
            print(f"{portion:12}" + "  ".join(f"{l.lower()} {len(cases.get(l.lower(), []))} complaints / "
                                              f"{sum(len(c['want']) for c in cases.get(l.lower(), []))} values" for l in LANGUAGES))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
