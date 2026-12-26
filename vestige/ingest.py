"""Daily NCRP export ingestion (XLSX/CSV) with header detection and column aliasing."""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from . import audit, db
from .audit import sha256_bytes
from .extract import EMPTY_CELL, Extractor
from .normalize import canonical

# canonical field -> accepted header spellings (lowercased, punctuation stripped)
ALIASES = {
    "complaint_id": ["complaint id", "acknowledgement no", "acknowledgement number", "ack no", "complaint no",
                     "complaint number", "ncrp id", "id"],
    "narrative": ["crime additional information", "additional information", "crime additional info",
                  "complaint description", "description", "incident details", "narrative", "details"],
    "reported_at": ["complaint date", "reported date", "date of complaint", "incident date", "date"],
    "district": ["district", "police district", "complainant district"],
    "category_reported": ["category", "crime category", "sub category", "subcategory", "category of complaint"],
    "suspect_name": ["suspect name", "accused name"],
    "suspect_mobile": ["suspect mobile", "suspect mobile no", "suspect phone", "suspect contact", "suspect mobile number"],
    "suspect_email": ["suspect email", "suspect email id"],
    "suspect_account": ["suspect bank account", "suspect account", "suspect account no", "beneficiary account"],
    "suspect_upi": ["suspect upi", "suspect upi id", "beneficiary upi", "upi id"],
    "suspect_url": ["suspect website", "suspect url", "suspect website/url", "website url", "url"],
    "suspect_social": ["suspect social media", "suspect social media id", "social media id", "suspect handle"],
    "suspect_other": ["suspect other id", "other identifier", "suspect id details"],
    "complainant_name": ["complainant name", "victim name", "name"],
    "complainant_mobile": ["complainant mobile", "complainant mobile no", "victim mobile", "mobile"],
    "complainant_email": ["complainant email", "victim email", "email"],
    "complainant_account": ["complainant account", "victim account", "complainant bank account"],
}
SUSPECT_FIELDS = [k for k in ALIASES if k.startswith("suspect_")]
COMPLAINANT_FIELDS = [k for k in ALIASES if k.startswith("complainant_")]


def _clean(h: object) -> str:
    return re.sub(r"[^a-z0-9/ ]", "", str(h or "").strip().lower()).strip()


def _read_rows(filename: str, content: bytes) -> list[list[str]]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        return [["" if v is None else (v.isoformat() if isinstance(v, datetime) else str(v)) for v in row]
                for row in ws.iter_rows(values_only=True)]
    text = None
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("could not decode CSV (tried UTF-8, UTF-16, CP1252)")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        counts = {d: text[:8192].count(d) for d in ",;\t|"}
        delim = max(counts, key=counts.get)

        class dialect(csv.excel):  # noqa: N801
            delimiter = delim
    return [row for row in csv.reader(io.StringIO(text), dialect)]


# spreadsheets shorten long numbers to this, and the missing digits cannot be recovered
SHORTENED = re.compile(r"\d(?:[.,]\d+)?E\+\d+", re.I)
READABLE = {"account": "bank account", "upi": "UPI ID", "social": "social media ID", "mobile": "mobile number", "email": "e-mail", "url": "website"}


def _unread(rec: dict, extractor: Extractor) -> list[str]:
    """Reasons for suspect cells that hold something the app cannot use, so nothing is dropped without a word."""
    out = []
    for column, name in READABLE.items():
        value = rec.get(f"suspect_{column}") or ""
        if SHORTENED.fullmatch(value):
            out.append(f"the suspect {name} was shortened by the spreadsheet to {value}, so its digits are lost")
        elif value and not EMPTY_CELL.fullmatch(value) and not extractor.extract_field(value, column, rec["narrative"]):
            out.append(f"the suspect {name} \"{value[:60]}\" could not be read")
    return out


def _add_suspects(rec: dict) -> tuple[list[str], bool]:
    """Add suspect details from a repeated acknowledgement number to the stored complaint. Returns (columns added to, same text)."""
    kept = db.one("SELECT suspect, narrative FROM complaints WHERE complaint_id=?", (rec["complaint_id"],))
    suspect, added = db.unj(kept["suspect"], {}) or {}, []
    for f in SUSPECT_FIELDS:
        name, new = f.replace("suspect_", ""), rec[f]
        have = {canonical(v) for v in (suspect.get(name) or "").split(";")}
        if new and not EMPTY_CELL.fullmatch(new) and not {canonical(v) for v in new.split(";")} <= have:
            suspect[name] = f"{suspect[name]}; {new}" if suspect.get(name) else new
            added.append(name)
    if added:
        db.run("UPDATE complaints SET suspect=? WHERE complaint_id=?", (db.j(suspect), rec["complaint_id"]))
    return added, not rec["narrative"] or canonical(rec["narrative"]) == canonical(kept["narrative"] or "")


def map_columns(header: list[str]) -> dict[str, int]:
    cleaned = [_clean(h) for h in header]
    mapping: dict[str, int] = {}
    for field, names in ALIASES.items():
        for name in names:                 # exact matches first, in alias priority order
            if name in cleaned and cleaned.index(name) not in mapping.values():
                mapping[field] = cleaned.index(name)
                break
    for field, names in ALIASES.items():  # then "contains" matches for long headers
        if field in mapping:
            continue
        for i, h in enumerate(cleaned):
            if i not in mapping.values() and any(len(n) > 5 and n in h for n in names):
                mapping[field] = i
                break
    return mapping


def parse(filename: str, content: bytes) -> dict:
    rows = _read_rows(filename, content)
    header_idx, mapping = None, {}
    for i, row in enumerate(rows[:15]):
        m = map_columns(row)
        if "narrative" in m and len(m) >= 2:
            header_idx, mapping = i, m
            break
    if header_idx is None:
        found = [r for r in rows[:1]]
        raise ValueError("No 'Crime Additional Information' (narrative) column found in the first 15 rows. "
                         f"Columns seen: {found[0] if found else []}")
    header = rows[header_idx]
    records, problems = [], []
    for n, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if not any(str(c).strip() for c in row):
            continue
        get = lambda f: str(row[mapping[f]]).strip() if f in mapping and mapping[f] < len(row) else ""  # noqa: E731
        rec = {f: get(f) for f in ALIASES}
        if not rec["narrative"] and not any(rec[f] for f in SUSPECT_FIELDS):
            problems.append({"row": n, "reason": "empty narrative and no suspect details"})
            continue
        if not rec["complaint_id"]:
            rec["complaint_id"] = f"ROW-{sha256_bytes((filename + str(n)).encode())[:10]}"
            problems.append({"row": n, "reason": "missing complaint ID; generated " + rec["complaint_id"]})
        records.append(rec)
    return {"records": records, "problems": problems, "header": header,
            "column_map": {f: header[i] for f, i in mapping.items()}}


def ingest(filename: str, content: bytes, username: str) -> dict:
    parsed = parse(filename, content)
    digest = sha256_bytes(content)
    batch_id = db.run("INSERT INTO batches(filename,sha256,ingested_at,rows,imported,skipped,problems,column_map,username) "
                      "VALUES(?,?,?,?,?,?,?,?,?)",
                      (filename, digest, db.now(), len(parsed["records"]), 0, 0, db.j(parsed["problems"]),
                       db.j(parsed["column_map"]), username))
    imported, duplicates, updated, notes, extractor = [], [], [], [], Extractor()
    for rec in parsed["records"]:
        if db.one("SELECT 1 FROM complaints WHERE complaint_id=?", (rec["complaint_id"],)):
            duplicates.append(rec["complaint_id"])
            added, same_text = _add_suspects(rec)
            if added:
                updated.append(rec["complaint_id"])
                notes += [{"row": None, "reason": f"{rec['complaint_id']}: {r}"} for r in _unread(rec, extractor)]
            notes.append({"row": None, "reason": f"repeated complaint ID {rec['complaint_id']}: "
                          + (f"new suspect details added ({', '.join(added)})" if added else "no new suspect details, skipped")
                          + ("" if same_text else "; its different complaint text was not kept")})
            continue
        complainant = {f.replace("complainant_", ""): rec[f] for f in COMPLAINANT_FIELDS if rec[f]}
        suspect = {f.replace("suspect_", ""): rec[f] for f in SUSPECT_FIELDS if rec[f]}
        db.run("INSERT INTO complaints(complaint_id,batch_id,reported_at,district,category_reported,narrative,"
               "complainant,suspect,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
               (rec["complaint_id"], batch_id, rec["reported_at"], rec["district"], rec["category_reported"],
                rec["narrative"], db.j(complainant), db.j(suspect), db.now()))
        imported.append(rec["complaint_id"])
        notes += [{"row": None, "reason": f"{rec['complaint_id']}: {r}"} for r in _unread(rec, extractor)]
    problems = parsed["problems"] + notes
    db.run("UPDATE batches SET imported=?, skipped=?, problems=? WHERE id=?",
           (len(imported), len(duplicates), db.j(problems), batch_id))
    audit.log(username, "ingest", filename, f"batch={batch_id} sha256={digest} imported={len(imported)} dup={len(duplicates)} updated={len(updated)}" + (f" ids={','.join(dict.fromkeys(updated))[:500]}" if updated else ""))
    return {"batch_id": batch_id, "sha256": digest, "imported": imported, "duplicates": duplicates, "updated": list(dict.fromkeys(updated)),
            "problems": problems, "column_map": parsed["column_map"]}
