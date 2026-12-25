"""Draft Section 79(3)(b) notices (requirement o). Drafts only; nothing is ever sent by the system.

Preconditions: the website classification must be human-verified (accepted or modified, not benign/rejected).
The draft goes to the specially authorised officer, who approves or rejects it in the application;
dispatch is a manual, offline act outside this software.
"""
from __future__ import annotations

from pathlib import Path

from . import audit, config, db, ownership, pipeline
from .audit import sha256_file


FLAG_HEADING = "Red flags confirmed by the reviewing officer"


class NotVerified(Exception):
    pass


def verification(wid: int) -> dict | None:
    r = db.one("SELECT * FROM reviews WHERE target_type='website' AND target_id=? ORDER BY id DESC LIMIT 1", (str(wid),))
    return r


def _context(wid: int) -> dict:
    w = db.one("SELECT * FROM websites WHERE id=?", (wid,))
    rv = verification(wid)
    if not rv or rv["decision"] not in ("accept", "modify"):
        raise NotVerified("A notice can only be drafted after an officer accepts or modifies the classification.")
    val = db.unj(rv["value"], {}) or {}
    if val.get("website_type") == "benign":
        raise NotVerified("The verified classification is Benign; no notice can be drafted.")
    a = db.one("SELECT * FROM assessments WHERE website_id=? AND current=1", (wid,)) or {}
    risk = db.unj(a.get("risk"), {}) or {}
    pay = db.unj(a.get("payment"), {}) or {}
    cls = db.unj(a.get("classification"), {}) or {}
    cap = db.one("SELECT * FROM captures WHERE website_id=? AND profile='desktop' ORDER BY id DESC LIMIT 1", (wid,)) or {}
    intel = db.one("SELECT data FROM domain_intel WHERE domain=?", (w["domain"],))
    summary = ((db.unj(intel["data"], {}) if intel else {}) or {}).get("summary") or {}
    complaints = [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM website_complaints WHERE website_id=?", (wid,))]
    # only flags an officer confirmed go into a notice; the rest stay in the application as automated indications
    decisions = pipeline.flag_decisions(wid)
    confirmed_flags = [f for f in risk.get("flags", []) + (pay.get("score") or {}).get("flags", []) if decisions.get(f["id"]) == "confirm"]
    confirmed_flags = list({f.get("reason") or f["name"]: f for f in confirmed_flags}.values())
    tpl = config.load("notice_templates")
    type_id = val.get("website_type") or cls.get("website_type")
    names = {c["id"]: c["name"] for c in config.load("categories")["website_types"]}
    key = tpl.get("type_map", {}).get(type_id, tpl.get("default_template", "generic"))
    justification = tpl["templates"].get(key, tpl["templates"]["generic"])["justification"].format(classification=names.get(type_id, type_id))
    linking = db.kv_get("linking", {}) or {}
    campaign = next((c for c in linking.get("campaigns", []) if set(complaints) & set(c["members"])), None)
    identifiers, withheld = ownership.for_notice(wid, (pay.get("table") or {}).get("Payment identifiers", []))
    return {"identifiers": identifiers, "withheld": withheld, "w": w, "review": rv, "verified": val, "risk": risk, "pay": pay, "cap": cap, "summary": summary,
            "complaints": complaints, "flags": confirmed_flags, "tpl": tpl, "justification": justification,
            "type_name": names.get(type_id, type_id), "campaign": campaign}


def _lines(ctx: dict) -> list[tuple[str, str]]:
    w, cap, s, pay = ctx["w"], ctx["cap"], ctx["summary"], ctx["pay"].get("table", {})
    return [
        ("Resource (URL)", w["url"]),
        ("Final URL after redirection", cap.get("final_url") or "—"),
        ("Page on platform" if "/" in w["domain"] else "Domain", w["domain"]),
        ("Verified classification", f"{ctx['type_name']} (verified by {ctx['review']['username']} on {ctx['review']['ts']})"),
        ("Registrar / abuse contact", f"{s.get('registrar') or '—'} / {s.get('abuse_email') or '—'}"),
        ("Hosting / IP / ASN", f"{s.get('hosting_org') or '—'} / {s.get('ip') or '—'} / {s.get('asn') or '—'}"),
        ("Evidence captured at", cap.get("ts") or "—"),
        ("Page title", cap.get("title") or "—"),
        ("Screenshot SHA-256", cap.get("screenshot_sha256") or "not available"),
        ("Page HTML SHA-256", cap.get("html_sha256") or "not available"),
        ("Officer's remarks", ctx["review"]["remarks"] or "—"),
        ("Supporting evidence recorded", ctx["review"]["evidence"] or "—"),
        ("Payment methods / gateway displayed", f"{pay.get('Payment Mode') or '—'} / {pay.get('Gateway Domain') or '—'}"),
        ("Payment identifiers displayed", ", ".join(ctx["identifiers"]) or ("none confirmed by an officer" if ctx["withheld"] else "—")),
        ("Automated risk assessment (decision support)", f"{ctx['risk'].get('level')} ({ctx['risk'].get('percent')}%), {ctx['risk'].get('red_flags')} red flags"),
        ("NCRP complaint references", ", ".join(ctx["complaints"][:20])),
        ("Linked campaign", f"{ctx['campaign']['id']} ({ctx['campaign']['size']} complaints)" if ctx["campaign"] else "—"),
    ]


def generate(wid: int, username: str) -> dict:
    ctx = _context(wid)
    out_dir = config.data_dir() / "notices"
    out_dir.mkdir(parents=True, exist_ok=True)
    nid = db.run("INSERT INTO notices(website_id,ts,created_by,status) VALUES(?,?,?,?)", (wid, db.now(), username, "pending approval"))
    ref = f"VI/79(3)(b)/{nid:05d}"
    docx_path, pdf_path = out_dir / f"notice_{nid}.docx", out_dir / f"notice_{nid}.pdf"
    _docx(ctx, ref, docx_path)
    _pdf(ctx, ref, pdf_path)
    dh, ph = sha256_file(docx_path), sha256_file(pdf_path)
    audit.register_evidence("notice_docx", str(docx_path), wid, None)
    audit.register_evidence("notice_pdf", str(pdf_path), wid, None)
    db.run("UPDATE notices SET docx_path=?, pdf_path=?, docx_sha256=?, pdf_sha256=? WHERE id=?",
           (config.rel_data(docx_path), config.rel_data(pdf_path), dh, ph, nid))
    audit.log(username, "draft_notice", ctx["w"]["url"], f"notice={nid} docx={dh} pdf={ph}")
    return {"id": nid, "ref": ref, "status": "pending approval", "docx_sha256": dh, "pdf_sha256": ph, "withheld": ctx["withheld"]}


def decide(nid: int, decision: str, username: str, remarks: str = "") -> dict:
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be approved or rejected")
    n = db.one("SELECT * FROM notices WHERE id=?", (nid,))
    if not n:
        raise ValueError("notice not found")
    if n["status"] != "pending approval":
        raise ValueError(f"notice already decided ({n['status']})")
    if n["created_by"] == username:
        raise PermissionError("The officer who drafted a notice cannot approve it (four-eyes rule).")
    if decision == "approved":
        if not n["docx_path"] or not n["pdf_path"]:
            raise ValueError("draft files are missing; generate the draft again")
        try:
            _context(n["website_id"])   # the classification must still be human-verified and not benign
        except NotVerified as e:
            raise ValueError(f"cannot approve: {e}")
    status = "approved – dispatch manually" if decision == "approved" else "rejected"
    c = db.conn()
    cur = c.execute("UPDATE notices SET status=?, decided_by=?, decided_at=?, remarks=? WHERE id=? AND status='pending approval'",
                    (status, username, db.now(), remarks, nid))
    c.commit()
    if cur.rowcount != 1:
        raise ValueError("notice was decided by someone else in the meantime")
    audit.log(username, f"notice_{decision}", str(nid), remarks)
    return {"id": nid, "status": status}


def _docx(ctx: dict, ref: str, path: Path) -> None:
    from docx import Document
    from docx.shared import Pt, Inches, RGBColor
    tpl = ctx["tpl"]
    d = Document()
    p = d.add_paragraph()
    r = p.add_run(tpl["watermark"])
    r.bold, r.font.color.rgb, r.font.size = True, RGBColor(0xC0, 0x1B, 0x1B), Pt(10)
    d.add_heading(tpl["header"], level=1)
    d.add_paragraph(f"Reference: {ref}        Date: {db.now()[:10]}")
    d.add_paragraph("To: The Grievance Officer / Nodal Officer of the intermediary concerned")
    d.add_paragraph(ctx["justification"])
    t = d.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in _lines(ctx):
        row = t.add_row().cells
        row[0].text, row[1].text = k, str(v)
    if ctx["flags"]:
        d.add_heading(FLAG_HEADING, level=2)
        for f in ctx["flags"][:15]:
            d.add_paragraph(f"{f['name']}: {f.get('reason', '')}", style="List Bullet")
    shot = config.abs_data(ctx["cap"].get("screenshot_path"))
    if shot and shot.exists():
        d.add_heading("Screenshot (as captured)", level=2)
        try:
            d.add_picture(str(shot), width=Inches(5.8))
        except Exception:  # noqa: BLE001
            d.add_paragraph("[screenshot could not be embedded; see evidence vault]")
    d.add_paragraph("You are requested to remove or disable access to the above resource. [Legal Section to insert statutory wording and timelines.]")
    d.add_paragraph(tpl["authority_block"])
    d.save(str(path))


def _pdf(ctx: dict, ref: str, path: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    tpl = ctx["tpl"]
    st = getSampleStyleSheet()
    body = st["BodyText"]
    story = [Paragraph(f"<font color='#c01b1b'><b>{escape(tpl['watermark'])}</b></font>", body), Spacer(1, 6),
             Paragraph(escape(tpl["header"]), st["Heading2"]),
             Paragraph(f"Reference: {ref} &nbsp;&nbsp; Date: {db.now()[:10]}", body),
             Paragraph("To: The Grievance Officer / Nodal Officer of the intermediary concerned", body), Spacer(1, 6),
             Paragraph(escape(ctx["justification"]), body), Spacer(1, 8)]
    data = [[Paragraph(f"<b>{escape(k)}</b>", body), Paragraph(escape(str(v)), body)] for k, v in _lines(ctx)]
    t = Table(data, colWidths=[5 * cm, 11.5 * cm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [t, Spacer(1, 8)]
    if ctx["flags"]:
        story.append(Paragraph(FLAG_HEADING, st["Heading3"]))
        for f in ctx["flags"][:15]:
            story.append(Paragraph(f"• {escape(f['name'])}: {escape(f.get('reason', ''))}", body))
    shot = config.abs_data(ctx["cap"].get("screenshot_path"))
    if shot and shot.exists():
        try:
            from PIL import Image as PILImage
            with PILImage.open(shot) as im:
                wpx, hpx = im.size
            width = 15 * cm
            height = min(width * hpx / wpx, 16 * cm)
            story += [Spacer(1, 8), Paragraph("Screenshot (as captured)", st["Heading3"]), Image(str(shot), width=width, height=height, kind="proportional")]
        except Exception:  # noqa: BLE001
            pass
    story += [Spacer(1, 8), Paragraph("You are requested to remove or disable access to the above resource. [Legal Section to insert statutory wording and timelines.]", body),
              Spacer(1, 8), Paragraph(escape(tpl["authority_block"]).replace("\n", "<br/>"), body)]
    SimpleDocTemplate(str(path), pagesize=A4, title=f"DRAFT notice {ref}").build(story)
