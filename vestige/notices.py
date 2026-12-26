"""Draft Section 79(3)(b) notices (requirement o). Drafts only; nothing is ever sent by the system.

Preconditions: the website classification must be human-verified (accepted or modified, not benign/rejected).
The draft goes to the specially authorised officer, who approves or rejects it in the application;
dispatch is a manual, offline act outside this software.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import audit, config, db, ownership, pipeline
from .audit import sha256_file


FLAG_HEADING = "Red flags confirmed by the reviewing officer"
TAMIL_FONT = "Nirmala UI"                                        # part of Windows; joins Tamil letters and vowel signs correctly
LEGAL_GAP = "[Legal Section to insert statutory wording and timelines.]"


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
    names = {c["id"]: c["name"] for c in config.load("categories")["website_types"]}
    type_id = val.get("website_type")
    if type_id not in names:                                         # never filled in from the suggestion
        raise NotVerified("The officer's decision has no website type; record the decision again.")
    if type_id == "benign":
        raise NotVerified("The verified classification is Benign; no notice can be drafted.")
    a = db.one("SELECT * FROM assessments WHERE website_id=? AND current=1", (wid,)) or {}
    risk = db.unj(a.get("risk"), {}) or {}
    pay = db.unj(a.get("payment"), {}) or {}
    cap = db.one("SELECT * FROM captures WHERE website_id=? AND profile='desktop' ORDER BY id DESC LIMIT 1", (wid,)) or {}
    complaints = [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM website_complaints WHERE website_id=?", (wid,))]
    # only flags an officer confirmed go into a notice; the rest stay in the application as automated indications
    decisions = pipeline.flag_decisions(wid)
    seen = pipeline.confirmed_reasons(wid)                           # as the officer saw them, not as a later capture words them
    confirmed_flags = [{"id": f["id"], "name": f["name"], "reason": seen.get(f["id"], "")}
                       for f in risk.get("flags", []) + (pay.get("score") or {}).get("flags", []) if decisions.get(f["id"]) == "confirm"]
    confirmed_flags = list({f["reason"] or f["name"]: f for f in confirmed_flags}.values())
    tpl = config.load("notice_templates")
    identifiers, withheld = ownership.for_notice(wid, (pay.get("table") or {}).get("Payment identifiers", []))
    return {"identifiers": identifiers, "withheld": withheld, "w": w, "review": rv, "verified": val, "risk": risk, "pay": pay, "cap": cap,
            "complaints": complaints, "flags": confirmed_flags, "tpl": tpl,
            "type_id": type_id, "type_name": names.get(type_id, type_id)}


def opening(ctx: dict) -> str:
    """The first paragraph: complaint references, the confirmed type and the confirmed red flags, and nothing else."""
    findings = f'website type "{ctx["type_name"]}"'
    if ctx["flags"]:
        findings += "; red flags: " + ", ".join(f["name"] for f in ctx["flags"])
    ids = ", ".join(ctx["complaints"]) or "[no complaint reference recorded]"
    return ctx["tpl"]["opening"].replace("{complaints}", ids).replace("{findings}", findings).strip()


def grounds(ctx: dict) -> str:
    """What the confirmed website type means, in the wording kept for that type. It says nothing about this website beyond its type."""
    return (ctx["tpl"]["type_grounds"].get(ctx["type_id"]) or "").strip()


def _bullets(ctx: dict) -> list[str]:
    return [f"{f['name']}: {f['reason']}" if f["reason"] else f["name"] for f in ctx["flags"]]


def _ist(ts: str | None) -> str:
    """Stored times are UTC; a notice shows Indian time and says so."""
    if not ts:
        return "—"
    return datetime.fromisoformat(ts).astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d-%m-%Y %H:%M:%S IST")


def _lines(ctx: dict) -> list[tuple[str, str]]:
    """Reference data of the page and its saved copy, plus what an officer recorded. Automated findings and lookups stay in the application."""
    w, cap = ctx["w"], ctx["cap"]
    return [
        ("Resource (URL)", w["url"]),
        ("Final URL after redirection", cap.get("final_url") or "—"),
        ("Page on platform" if "/" in w["domain"] else "Domain", w["domain"]),
        ("Verified classification", f"{ctx['type_name']} (verified by {ctx['review']['username']} on {_ist(ctx['review']['ts'])})"),
        ("Evidence captured at", _ist(cap.get("ts"))),
        ("Page title", cap.get("title") or "—"),
        ("Screenshot SHA-256", cap.get("screenshot_sha256") or "not available"),
        ("Page HTML SHA-256", cap.get("html_sha256") or "not available"),
        ("Officer's remarks", ctx["review"]["remarks"] or "—"),
        ("Supporting evidence recorded", ctx["review"]["evidence"] or "—"),
        ("Payment identifiers confirmed by an officer", ", ".join(ctx["identifiers"]) or "none"),
        ("NCRP complaint references", ", ".join(ctx["complaints"]) or "—"),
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
    from docx.oxml.ns import qn
    from docx.shared import Pt, Inches, RGBColor
    tpl = ctx["tpl"]
    d = Document()
    d.styles["Normal"].element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), TAMIL_FONT)
    p = d.add_paragraph()
    r = p.add_run(tpl["watermark"])
    r.bold, r.font.color.rgb, r.font.size = True, RGBColor(0xC0, 0x1B, 0x1B), Pt(10)
    d.add_heading(tpl["header"], level=1)
    d.add_paragraph(f"Reference: {ref}        Date: {db.now()[:10]}")
    d.add_paragraph("To: The Grievance Officer / Nodal Officer of the intermediary concerned")
    d.add_paragraph().add_run(tpl["opening_status"]).italic = True
    d.add_paragraph(opening(ctx))
    if grounds(ctx):
        d.add_paragraph(grounds(ctx))
    t = d.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in _lines(ctx):
        row = t.add_row().cells
        row[0].text, row[1].text = k, str(v)
    if ctx["flags"]:
        d.add_heading(FLAG_HEADING, level=2)
        for line in _bullets(ctx):
            d.add_paragraph(line, style="List Bullet")
    shot = config.abs_data(ctx["cap"].get("screenshot_path"))
    if shot and shot.exists():
        d.add_heading("Screenshot (as captured)", level=2)
        try:
            d.add_picture(str(shot), width=Inches(5.8))
        except Exception:  # noqa: BLE001
            d.add_paragraph("[screenshot could not be embedded; see evidence vault]")
    d.add_paragraph(LEGAL_GAP)
    d.add_paragraph(tpl["authority_block"])
    d.save(str(path))


def _drawable(text: str) -> bool:
    """True if the PDF library's built-in fonts have every character. Tamil, Hindi and the rupee sign are not in them."""
    try:
        text.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def _pdf(ctx: dict, ref: str, path: Path) -> None:
    """Notices in Latin letters use the PDF library. Others are printed by the browser used for screenshots, which can join Tamil letters."""
    everything = [opening(ctx), grounds(ctx), *_bullets(ctx), *(str(v) for _, v in _lines(ctx)), *(ctx["tpl"][k] for k in ("watermark", "header", "opening_status", "authority_block"))]
    if all(map(_drawable, everything)):
        return _pdf_basic(ctx, ref, path)
    try:
        _pdf_browser(ctx, ref, path)
    except Exception as e:  # noqa: BLE001 - no browser: say which text is missing instead of printing boxes
        audit.log("system", "notice_pdf_fallback", ref, f"{type(e).__name__}: {str(e)[:150]}")
        _pdf_basic(ctx, ref, path)


def _pdf_browser(ctx: dict, ref: str, path: Path) -> None:
    import base64
    from html import escape
    from playwright.sync_api import sync_playwright
    from .capture import BROWSER_ARGS
    tpl = ctx["tpl"]
    rows = "".join(f"<tr><th>{escape(k)}</th><td>{escape(str(v))}</td></tr>" for k, v in _lines(ctx))
    flags = f"<h3>{FLAG_HEADING}</h3><ul>{''.join(f'<li>{escape(x)}</li>' for x in _bullets(ctx))}</ul>" if ctx["flags"] else ""
    shot = config.abs_data(ctx["cap"].get("screenshot_path"))
    image = (f"<h3>Screenshot (as captured)</h3><img src='data:image/png;base64,{base64.b64encode(shot.read_bytes()).decode()}'>" if shot and shot.exists() else "")
    page_html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>DRAFT notice {escape(ref)}</title><style>
      body{{font:10pt/1.4 Arial,'{TAMIL_FONT}',sans-serif;margin:0}} h2{{font-size:14pt;margin:8pt 0}} h3{{font-size:12pt;margin:10pt 0 4pt}} p{{margin:5pt 0}}
      table{{border-collapse:collapse;width:100%;margin:8pt 0}} th,td{{border:.4pt solid #808080;padding:3pt 5pt;text-align:left;vertical-align:top;overflow-wrap:anywhere}}
      th{{width:30%}} tr,img{{break-inside:avoid}} h3{{break-after:avoid}} img{{max-width:15cm;max-height:16cm}} .mark{{color:#c01b1b;font-weight:bold}}</style></head><body>
      <p class="mark">{escape(tpl['watermark'])}</p><h2>{escape(tpl['header'])}</h2><p>Reference: {escape(ref)} &nbsp;&nbsp; Date: {db.now()[:10]}</p>
      <p>To: The Grievance Officer / Nodal Officer of the intermediary concerned</p><p><i>{escape(tpl['opening_status'])}</i></p>
      <p>{escape(opening(ctx))}</p><p>{escape(grounds(ctx))}</p><table>{rows}</table>{flags}{image}
      <p>{escape(LEGAL_GAP)}</p><p style="white-space:pre-line">{escape(tpl['authority_block'])}</p></body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=BROWSER_ARGS)
        try:
            tab = b.new_context(java_script_enabled=False, offline=True).new_page()
            tab.set_content(page_html)
            tab.pdf(path=str(path), format="A4", margin={k: "2cm" for k in ("top", "right", "bottom", "left")})
        finally:
            b.close()


def _pdf_basic(ctx: dict, ref: str, path: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape as xml_escape

    def escape(text: str) -> str:
        return xml_escape(text if _drawable(text) else "[This text is not in Latin letters and could not be drawn here. See the Word version of this notice.]")
    tpl = ctx["tpl"]
    st = getSampleStyleSheet()
    body = st["BodyText"]
    story = [Paragraph(f"<font color='#c01b1b'><b>{escape(tpl['watermark'])}</b></font>", body), Spacer(1, 6),
             Paragraph(escape(tpl["header"]), st["Heading2"]),
             Paragraph(f"Reference: {ref} &nbsp;&nbsp; Date: {db.now()[:10]}", body),
             Paragraph("To: The Grievance Officer / Nodal Officer of the intermediary concerned", body), Spacer(1, 6),
             Paragraph(f"<i>{escape(tpl['opening_status'])}</i>", body), Paragraph(escape(opening(ctx)), body)]
    story += [Paragraph(escape(grounds(ctx)), body)] if grounds(ctx) else []
    story.append(Spacer(1, 8))
    data = [[Paragraph(f"<b>{escape(k)}</b>", body), Paragraph(escape(str(v)), body)] for k, v in _lines(ctx)]
    t = Table(data, colWidths=[5 * cm, 11.5 * cm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [t, Spacer(1, 8)]
    if ctx["flags"]:
        story.append(Paragraph(FLAG_HEADING, st["Heading3"]))
        for line in _bullets(ctx):
            story.append(Paragraph(f"• {escape(line)}", body))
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
    story += [Spacer(1, 8), Paragraph(LEGAL_GAP, body),
              Spacer(1, 8), Paragraph(escape(tpl["authority_block"]).replace("\n", "<br/>"), body)]
    SimpleDocTemplate(str(path), pagesize=A4, title=f"DRAFT notice {ref}").build(story)
