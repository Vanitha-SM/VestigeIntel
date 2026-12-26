"""Consolidated records (Section C) and CSV/XLSX export."""
from __future__ import annotations

import csv
import io

from . import db, payments, pipeline

FIELDS = ["Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source",
          "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator",
          "Payment Red Flags", "Website Red Flags", "Risk Score", "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available",
          "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time", "Campaign", "Domain Status",
          "Screenshot SHA-256", "Payment Risk %",
          "Verified Website Type", "Verified Fraud Type", "Payment Verification",
          "Model Website Type (unconfirmed)", "Model Fraud Type (unconfirmed)"]
VERDICT = {"accept": "Confirmed", "modify": "Confirmed (modified)", "reject": "Rejected", "further": "Requires Further Examination",
           "benign": "Rejected (Benign/False Positive)"}


def records() -> list[dict]:
    link = db.kv_get("linking", {}) or {}
    camp_of = {m: c["id"] for c in link.get("campaigns", []) for m in c["members"]}
    out = []
    for w in db.rows("SELECT * FROM websites ORDER BY id"):
        a = db.one("SELECT * FROM assessments WHERE website_id=? AND current=1", (w["id"],)) or {}
        risk, pay, cls = (db.unj(a.get("risk"), {}) or {}), (db.unj(a.get("payment"), {}) or {}), (db.unj(a.get("classification"), {}) or {})
        cap = db.one("SELECT * FROM captures WHERE website_id=? AND profile='desktop' ORDER BY id DESC LIMIT 1", (w["id"],)) or {}
        intel = db.one("SELECT data FROM domain_intel WHERE domain=?", (w["domain"],))
        s = ((db.unj(intel["data"], {}) if intel else {}) or {}).get("summary") or {}
        rv = db.one("SELECT * FROM reviews WHERE target_type='website' AND target_id=? ORDER BY id DESC LIMIT 1", (str(w["id"]),))
        rval = (db.unj(rv["value"], {}) if rv else {}) or {}
        table = pay.get("table") or {}
        pscore = pay.get("score") or {}
        bl = cls.get("blacklist") or {}
        verified = bool(rv) and rv["decision"] in ("accept", "modify", "benign")
        hosted = "/" in w["domain"]
        complaints = [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM website_complaints WHERE website_id=?", (w["id"],))] or [""]
        for cid in complaints:
            out.append({
                "website_id": w["id"],
                "Complaint ID": cid, "URL": w["url"], "Final URL": cap.get("final_url") or "", "Domain": w["domain"],
                "Website Type": cls.get("website_type_name") or "", "Fraud Type": cls.get("fraud_type_name") or "",
                "Blacklist Status": {"Confirmed Blacklisted": "Yes", "Not Found": "No", "Reported": "Yes (Reported)", "Suspected": "Yes (Suspected)"}.get(bl.get("status"), "Unknown") if bl else "Unknown",
                "Blacklist Source": bl.get("source") or "",
                "Domain Age": f"{s['age_days']} days (created {str(s.get('created'))[:10]})" if s.get("age_days") is not None else "Not applicable (page on a platform)" if hosted else "Unavailable",
                "Hosting/IP": " / ".join(x for x in [s.get("ip"), s.get("hosting_org"), s.get("asn")] if x) or "Unavailable",
                "Payment Mode": table.get("Payment Mode", ""), "Payment Gateway": table.get("Gateway Domain") if table.get("Payment Gateway") == "Identified" else "Not Identified",
                "Anonymous Transfer": table.get("Anonymous Payment Indicator", ""), "Suspicious Payment Indicator": table.get("Suspicious Payment Indicator", ""),
                "Payment Red Flags": "; ".join(f["name"] for f in pscore.get("flags", [])),
                "Website Red Flags": "; ".join(f["name"] for f in risk.get("flags", [])),
                "Risk Score": "" if risk.get("percent") is None else risk["percent"], "Red-Flag Percentage": "" if risk.get("flag_percent") is None else risk["flag_percent"], "Risk Level": risk.get("level", ""),
                "AI Confidence": cls.get("confidence", ""), "Evidence Available": "Yes" if cap.get("screenshot_sha256") or cap.get("html_sha256") else "No",
                "Human Verification": VERDICT.get(rv["decision"], "Pending") if rv else "Pending",
                "Reviewer Remarks": rv["remarks"] if rv else "", "Action Recommended": rval.get("action") or risk.get("action", ""),
                "Date/Time": cap.get("ts") or "", "Campaign": camp_of.get(cid, ""), "Domain Status": cls.get("register_status", ""),
                "Screenshot SHA-256": cap.get("screenshot_sha256") or "", "Payment Risk %": "" if pscore.get("percent") is None else pscore["percent"],
                "Verified Website Type": rval.get("website_type_name") or "" if verified else "",
                "Verified Fraud Type": rval.get("fraud_type_name") or "" if verified and rv["decision"] != "benign" else "",
                "Model Website Type (unconfirmed)": (cls.get("model") or {}).get("website_type_name", ""),
                "Model Fraud Type (unconfirmed)": (cls.get("model") or {}).get("fraud_type_name", ""),
                "Payment Verification": payments.verification(pscore, pipeline.flag_decisions(w["id"]), rv["decision"] if rv else None),
            })
    return out


LEVELS = {"Critical": 0, "High": 1, "Medium": 2, "Not assessed": 3, "Low": 4}   # an unread page comes before one that was read and found quiet


def queue_order(record: dict) -> tuple:
    """Highest risk first. Only the risk assessment counts: a suggested type, "benign" included, never moves a site."""
    return LEVELS.get(record["Risk Level"], 9), -(record["Risk Score"] or 0), record["website_id"]


def _cell(value: object) -> object:
    """Text from complaints and web pages must not run as a formula when the export is opened in a spreadsheet."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def to_csv(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows({k: _cell(v) for k, v in r.items()} for r in rows)
    return buf.getvalue().encode("utf-8-sig")


def to_xlsx(rows: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Consolidated records"
    ws.append(FIELDS)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    for r in rows:
        ws.append([_cell(r.get(f, "")) for f in FIELDS])
    link = db.kv_get("linking", {}) or {}
    ws2 = wb.create_sheet("Campaigns")
    ws2.append(["Campaign", "Size", "Links", "Strong links", "Confidence", "Categories", "Key identifiers", "Rotation", "Pending bridges", "Members"])
    for c in link.get("campaigns", []):
        ws2.append([c["id"], c["size"], c["links"], c["strong_links"], c["confidence"], str(c["categories"]),
                    "; ".join(f"{k['type']}:{k['value']}" for k in c["key_identifiers"]),
                    "; ".join(f"{t}: {', '.join(v)}" for t, v in c["rotation"].items()), len(c["pending_bridges"]), ", ".join(c["members"])])
    ws3 = wb.create_sheet("Alerts")
    ws3.append(["Time", "Website", "Kind", "Severity", "Detail"])
    for a in db.rows("SELECT a.*, w.url FROM alerts a JOIN websites w ON w.id=a.website_id ORDER BY a.id DESC"):
        ws3.append([_cell(x) for x in (a["ts"], a["url"], a["kind"], a["severity"], a["detail"])])
    for sheet in (ws, ws2, ws3):
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(48, max(12, max(len(str(c.value or "")) for c in col[:50]) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
