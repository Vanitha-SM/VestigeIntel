"""HTTP API + static UI. Run with:  python run.py"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import audit, auth, capture, config, db, domain_intel, export, ingest, llm, monitor, notices, ownership, payments, pipeline, register
from .extract import registrable
from .questions import answers_for, identifier_action

app = FastAPI(title="Vestige Intel", version="0.1.0")
COOKIE = "vi_session"


@app.middleware("http")
async def no_cache_ui(request: Request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# ------------------------------------------------------------------ auth helpers
def current_user(request: Request) -> dict:
    u = auth.user_for(request.cookies.get(COOKIE))
    if not u:
        raise HTTPException(401, "not signed in")
    return u


def require(perm: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if perm not in user["permissions"]:
            raise HTTPException(403, f"your role ({user['role']}) lacks permission '{perm}'")
        return user
    return dep


class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, response: Response):
    try:
        token = auth.login(body.username, body.password)
    except auth.Locked as e:
        raise HTTPException(429, str(e))
    if not token:
        raise HTTPException(401, "invalid username or password")
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=8 * 3600)
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.logout(request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return {k: user[k] for k in ("username", "role", "permissions")}


class PasswordIn(BaseModel):
    new_password: str


@app.post("/api/password")
def password(body: PasswordIn, user: dict = Depends(current_user)):
    if len(body.new_password) < 10:
        raise HTTPException(400, "use at least 10 characters")
    auth.change_password(user["username"], body.new_password)
    return {"ok": True}


# ------------------------------------------------------------------ dashboard / jobs
@app.get("/api/summary")
def summary(user: dict = Depends(require("view"))):
    link = db.kv_get("linking", {}) or {}
    levels = {}
    for a in db.rows("SELECT risk FROM assessments WHERE current=1"):
        lv = (db.unj(a["risk"], {}) or {}).get("level", "?")
        levels[lv] = levels.get(lv, 0) + 1
    s = config.settings()
    return {
        "complaints": db.one("SELECT COUNT(*) n FROM complaints")["n"],
        "indicators": db.one("SELECT COUNT(*) n FROM indicators WHERE role!='complainant'")["n"],
        "websites": db.one("SELECT COUNT(*) n FROM websites")["n"],
        "pending_review": db.one("SELECT COUNT(*) n FROM websites w WHERE NOT EXISTS (SELECT 1 FROM reviews r WHERE r.target_type='website' AND r.target_id=CAST(w.id AS TEXT))")["n"],
        "risk_levels": levels, "campaigns": len(link.get("campaigns", [])), "linking_stats": link.get("stats"),
        "flagged_identifiers": len(link.get("flagged_identifiers", [])),
        "alerts_open": db.one("SELECT COUNT(*) n FROM alerts WHERE acknowledged=0")["n"],
        "notices_pending": db.one("SELECT COUNT(*) n FROM notices WHERE status='pending approval'")["n"],
        "owners_waiting": ownership.queue()["shared"],
        "last_run": db.kv_get("last_run"), "last_monitor": db.kv_get("last_monitor"),
        "mode": {"live_lookups": s["network"]["allow_live_lookups"], "external_capture": s["network"]["allow_external_capture"],
                 "demo_replicas": bool((s.get("demo_hosts") or {}).get("enabled")), "browser": capture.browser_status(),
                 "llm": llm.status()},
        "batches": db.rows("SELECT id, filename, sha256, ingested_at, imported, skipped, username FROM batches ORDER BY id DESC LIMIT 10"),
    }


@app.get("/api/jobs/{jid}")
def get_job(jid: str, user: dict = Depends(require("view"))):
    j = pipeline.job(jid)
    if not j:
        raise HTTPException(404, "job not found")
    return j


# ------------------------------------------------------------------ ingest
@app.post("/api/ingest")
async def upload(file: UploadFile = File(...), user: dict = Depends(require("ingest"))):
    content = await file.read()
    try:
        res = ingest.ingest(file.filename or "upload.csv", content, user["username"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    res["job"] = pipeline.start_job("process batch", pipeline.full_run, list(dict.fromkeys(res["imported"] + res["updated"])), user["username"])
    return res


@app.post("/api/demo/load")
def demo_load(user: dict = Depends(require("ingest"))):
    sd = config.ROOT / "sample_data"
    register.seed_from_file(sd / "intel_seed.json", user["username"])
    content = (sd / "ncrp_sample.xlsx").read_bytes()
    res = ingest.ingest("ncrp_sample.xlsx", content, user["username"])
    ids = res["imported"] or [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM complaints")]
    res["job"] = pipeline.start_job("demo dataset", pipeline.full_run, ids, user["username"])
    return res


# ------------------------------------------------------------------ complaints
def _campaign_of() -> dict:
    link = db.kv_get("linking", {}) or {}
    return {m: c["id"] for c in link.get("campaigns", []) for m in c["members"]}


@app.get("/api/complaints")
def complaints(user: dict = Depends(require("view"))):
    camp = _campaign_of()
    counts = {r["complaint_id"]: r["n"] for r in db.rows("SELECT complaint_id, COUNT(*) n FROM indicators WHERE role!='complainant' GROUP BY complaint_id")}
    out = []
    for c in db.rows("SELECT complaint_id, reported_at, district, category_reported, fraud_type_name, narrative FROM complaints ORDER BY complaint_id"):
        out.append({**{k: c[k] for k in ("complaint_id", "reported_at", "district", "category_reported", "fraud_type_name")},
                    "excerpt": (c["narrative"] or "")[:160], "indicators": counts.get(c["complaint_id"], 0), "campaign": camp.get(c["complaint_id"])})
    return out


@app.get("/api/complaints/{cid}")
def complaint(cid: str, user: dict = Depends(require("view"))):
    c = db.one("SELECT * FROM complaints WHERE complaint_id=?", (cid,))
    if not c:
        raise HTTPException(404, "complaint not found")
    comp = db.unj(c["complainant"], {}) or {}
    if "view_complainant_pii" not in user["permissions"]:
        comp = {k: (v[:2] + "•••" if v else v) for k, v in comp.items()}
    else:
        audit.log(user["username"], "view_complainant_pii", cid, "")
    webs = db.rows("SELECT w.id, w.url, w.domain FROM websites w JOIN website_complaints wc ON wc.website_id=w.id WHERE wc.complaint_id=?", (cid,))
    link = db.kv_get("linking", {}) or {}
    links = [l for l in link.get("links", []) if cid in (l["a"], l["b"])]
    inds = db.rows("SELECT * FROM indicators WHERE complaint_id=? ORDER BY start", (cid,))
    for i in inds:
        i["also_in"] = register.repeated(i["type"], i["normalized"], cid) if i["role"] not in ("complainant", "reference") else []
    return {**{k: c[k] for k in ("complaint_id", "reported_at", "district", "category_reported", "narrative", "fraud_type", "fraud_type_name")},
            "complainant": comp, "suspect": db.unj(c["suspect"], {}),
            "indicators": inds,
            "llm": db.kv_get(f"llm_extract:{cid}"), "types": {**(db.kv_get(f"types:{cid}") or {}), "confirmed": pipeline.confirmed_fraud_type(cid)},
            "fraud_types": config.load("categories")["fraud_types"], "model_scores": llm.types_settings().get("measured"), "websites": webs, "campaign": _campaign_of().get(cid),
            "links": sorted(links, key=lambda l: -l["score"])[:40]}


class FraudTypeIn(BaseModel):
    fraud_type: str


@app.post("/api/complaints/{cid}/type")
def confirm_type(cid: str, body: FraudTypeIn, user: dict = Depends(require("review"))):
    try:
        pipeline.confirm_fraud_type(cid, body.fraud_type, user["username"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    pipeline.recompute_campaigns(user["username"])
    return {"ok": True}


class IndicatorReview(BaseModel):
    verified: bool
    role: str | None = None
    note: str = ""


@app.post("/api/indicators/{iid}")
def review_indicator(iid: int, body: IndicatorReview, user: dict = Depends(require("review"))):
    i = db.one("SELECT * FROM indicators WHERE id=?", (iid,))
    if not i:
        raise HTTPException(404, "indicator not found")
    role = body.role if body.role in ("suspect", "complainant", "unknown", "reference") else i["role"]
    db.run("UPDATE indicators SET verified=?, role=?, note=? WHERE id=?", (1 if body.verified else 0, role, body.note or i["note"], iid))
    ownership.record(i["complaint_id"], i["type"], i["normalized"], role, body.verified, user["username"])
    audit.log(user["username"], "review_indicator", f"{i['complaint_id']}:{i['type']}:{i['normalized']}", f"verified={body.verified} role={role} {body.note}")
    return {"ok": True}


class OwnerDecision(BaseModel):
    type: str
    value: str
    role: str
    complaint_ids: list[str] | None = None
    website_id: int | None = None


@app.get("/api/ownership")
def ownership_queue(user: dict = Depends(require("view"))):
    return ownership.queue()


@app.post("/api/ownership")
def confirm_owner(body: OwnerDecision, user: dict = Depends(require("review"))):
    try:
        n = ownership.decide(body.type, body.value, body.role, user["username"], body.complaint_ids, body.website_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    stats = pipeline.recompute_campaigns(user["username"])["stats"] if body.website_id is None else {}
    return {"complaints": n, "campaigns": stats.get("campaigns")}


# ------------------------------------------------------------------ websites
@app.get("/api/websites")
def websites(user: dict = Depends(require("view"))):
    recs = {}
    for r in export.records():
        recs.setdefault(r["website_id"], {**r, "complaints": []})["complaints"].append(r["Complaint ID"])
    return sorted(recs.values(), key=export.queue_order)


@app.get("/api/websites/{wid}")
def website(wid: int, user: dict = Depends(require("view"))):
    w = db.one("SELECT * FROM websites WHERE id=?", (wid,))
    if not w:
        raise HTTPException(404, "website not found")
    a = db.one("SELECT * FROM assessments WHERE website_id=? AND current=1", (wid,)) or {}
    caps = db.rows("SELECT id, ts, mode, profile, requested_url, final_url, status_code, redirect_chain, title, failure_reason, "
                   "html_sha256, screenshot_sha256, screenshot_path IS NOT NULL AS has_shot, elements, kit, payment, planner_log, ip "
                   "FROM captures WHERE website_id=? ORDER BY id DESC", (wid,))
    for c in caps:
        for k in ("redirect_chain", "elements", "kit", "payment", "planner_log"):
            c[k] = db.unj(c[k])
    intel = domain_intel.lookup(w["domain"]) if db.one("SELECT 1 FROM domain_intel WHERE domain=?", (w["domain"],)) else None
    complaints = [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM website_complaints WHERE website_id=?", (wid,))]
    camp = _campaign_of()
    decisions = pipeline.flag_decisions(wid)
    site_review = notices.verification(wid)
    pay = db.unj(a.get("payment")) or {}
    if pay.get("score"):
        ok, withheld = ownership.for_notice(wid, (pay.get("table") or {}).get("Payment identifiers", []))
        pay["notice_identifiers"] = {"allowed": ok, "withheld": withheld, "mode": ownership.mode()}
        pay["verification"] = payments.verification(pay["score"], decisions, site_review["decision"] if site_review else None)
    return {"website": w, "flag_decisions": decisions, "facts": db.unj(a.get("facts")), "risk": db.unj(a.get("risk")), "payment": pay,
            "classification": db.unj(a.get("classification")), "llm": db.unj(a.get("llm")), "assessed_at": a.get("ts"),
            "captures": caps, "intel": intel, "history": domain_intel.history(w["domain"]),
            "complaints": complaints, "campaigns": sorted({camp[c] for c in complaints if c in camp}),
            "reviews": db.rows("SELECT * FROM reviews WHERE (target_type='website' AND target_id=?) OR (target_type='flag' AND target_id LIKE ?) ORDER BY id DESC", (str(wid), f"{wid}:%")),
            "notices": db.rows("SELECT id, ts, created_by, status, decided_by, decided_at, docx_sha256, pdf_sha256 FROM notices WHERE website_id=? ORDER BY id DESC", (wid,)),
            "alerts": db.rows("SELECT * FROM alerts WHERE website_id=? ORDER BY id DESC LIMIT 50", (wid,)),
            "categories": config.load("categories"), "model_scores": llm.types_settings().get("measured")}


@app.post("/api/websites/{wid}/recapture")
def recapture(wid: int, user: dict = Depends(require("capture"))):
    def work(jid, wid_, u):
        res = pipeline.analyse_website(wid_, u)
        pipeline.recompute_campaigns(u)
        return res
    return {"job": pipeline.start_job("recapture", work, wid, user["username"])}


class ReviewIn(BaseModel):
    decision: str                       # accept | reject | modify | further | benign
    website_type: str | None = None
    fraud_type: str | None = None
    action: str | None = None
    remarks: str = ""
    evidence: str = ""


@app.post("/api/websites/{wid}/review")
def review(wid: int, body: ReviewIn, user: dict = Depends(require("review"))):
    if body.decision not in ("accept", "reject", "modify", "further", "benign"):
        raise HTTPException(400, "decision must be accept, reject, modify, further or benign")
    a = db.one("SELECT classification FROM assessments WHERE website_id=? AND current=1", (wid,))
    if not a:
        raise HTTPException(400, "website has not been assessed yet")
    cls = db.unj(a["classification"], {}) or {}
    cats = config.load("categories")
    wnames = {c["id"]: c["name"] for c in cats["website_types"]}
    fnames = {c["id"]: c["name"] for c in cats["fraud_types"]}
    if body.decision == "modify" and (body.website_type not in wnames or (body.fraud_type and body.fraud_type not in fnames)):
        raise HTTPException(400, "modify requires a valid website_type (and optional fraud_type) from config/categories.yaml")
    model = cls.get("model") or {}
    for key, picked in (("website_type", body.website_type), ("fraud_type", body.fraud_type)):
        if body.decision in ("accept", "modify") and not picked and key in cls.get("differs", []):
            raise HTTPException(400, f"the rules and the model give a different {key.replace('_', ' ')}; choose one")
        if body.decision == "accept" and picked and picked not in (cls.get(key), model.get(key)):
            raise HTTPException(400, f"that {key.replace('_', ' ')} was not suggested; use modify to choose another")
    chosen = body.decision in ("accept", "modify")
    wt = "benign" if body.decision == "benign" else (body.website_type if chosen else None) or cls.get("website_type")
    ft = (body.fraud_type if chosen else None) or cls.get("fraud_type")
    value = {"website_type": wt, "website_type_name": wnames.get(wt, wt), "fraud_type": ft, "fraud_type_name": fnames.get(ft, ft),
             "ai_recommendation": {k: cls.get(k) for k in ("website_type", "fraud_type", "confidence", "source")},
             "model_suggestion": {k: model.get(k) for k in ("status", "model", "website_type", "fraud_type")} if model else None, "action": body.action}
    db.run("INSERT INTO reviews(target_type,target_id,username,ts,decision,value,remarks,evidence) VALUES(?,?,?,?,?,?,?,?)",
           ("website", str(wid), user["username"], db.now(), body.decision, db.j(value), body.remarks, body.evidence))
    if body.decision == "benign":
        w = db.one("SELECT domain FROM websites WHERE id=?", (wid,))
        register.upsert_register(w["domain"], "domain", "Whitelisted or Benign", "", f"officer:{user['username']}", notes=body.remarks)
    elif body.decision in ("accept", "modify"):
        w = db.one("SELECT domain FROM websites WHERE id=?", (wid,))
        cur = db.one("SELECT status FROM register WHERE value=? AND kind='domain'", (w["domain"],))
        if not cur or cur["status"] in ("New", "Previously Reported"):
            register.upsert_register(w["domain"], "domain", "Under Monitoring", wt or "", f"officer:{user['username']}", notes="verified by officer")
    audit.log(user["username"], "review_website", str(wid), f"{body.decision} {db.j(value)} {body.remarks}")
    return {"ok": True}


class FlagIn(BaseModel):
    decision: str      # confirm | dismiss
    remarks: str = ""


@app.post("/api/websites/{wid}/flags/{flag_id}")
def review_flag(wid: int, flag_id: str, body: FlagIn, user: dict = Depends(require("review"))):
    if body.decision not in ("confirm", "dismiss"):
        raise HTTPException(400, "decision must be confirm or dismiss")
    if not db.one("SELECT 1 FROM websites WHERE id=?", (wid,)):
        raise HTTPException(404, "website not found")
    rules_ = config.load("scoring")["rules"] + config.load("payment_flags")["flags"]
    rule = next((r for r in rules_ if r["id"] == flag_id), None)
    if not rule:
        raise HTTPException(404, "unknown red flag")
    # the risk profile and the payment score both show some findings; one decision covers both
    a = db.one("SELECT risk, payment FROM assessments WHERE website_id=? AND current=1", (wid,)) or {}
    shown = {f["id"]: f.get("reason") for f in (db.unj(a.get("risk"), {}) or {}).get("flags", []) + ((db.unj(a.get("payment"), {}) or {}).get("score") or {}).get("flags", [])}
    for r in (r for r in rules_ if r["when"] == rule["when"]):
        db.run("INSERT INTO reviews(target_type,target_id,username,ts,decision,value,remarks,evidence) VALUES(?,?,?,?,?,?,?,?)",
               ("flag", f"{wid}:{r['id']}", user["username"], db.now(), body.decision, db.j({"reason": shown.get(r["id"])}), body.remarks, ""))
    audit.log(user["username"], "review_flag", f"{wid}:{flag_id}", f"{body.decision} {body.remarks}")
    res = pipeline.assess(wid, user["username"])
    return {"ok": True, "risk": res["risk"]}


# ------------------------------------------------------------------ evidence (role-based, every access audited)
def _capture(cid: int) -> dict:
    c = db.one("SELECT * FROM captures WHERE id=?", (cid,))
    if not c:
        raise HTTPException(404, "capture not found")
    return c


@app.get("/api/evidence/{cid}/screenshot")
def screenshot(cid: int, user: dict = Depends(require("view_evidence"))):
    c = _capture(cid)
    p = config.abs_data(c["screenshot_path"])
    if not p or not p.exists():
        raise HTTPException(404, "no screenshot for this capture")
    audit.log(user["username"], "view_evidence", f"capture {cid}", "screenshot")
    return FileResponse(p, media_type="image/png", headers={"X-SHA256": c["screenshot_sha256"] or ""})


@app.get("/api/evidence/{cid}/html")
def page_html(cid: int, user: dict = Depends(require("view_evidence"))):
    c = _capture(cid)
    p = config.abs_data(c["html_path"])
    if not p or not p.exists():
        raise HTTPException(404, "no HTML for this capture")
    audit.log(user["username"], "view_evidence", f"capture {cid}", "html")
    return PlainTextResponse(p.read_text(encoding="utf-8", errors="replace"), headers={"X-SHA256": c["html_sha256"] or ""})


@app.get("/api/evidence/verify")
def evidence_verify(user: dict = Depends(require("view_evidence"))):
    res = audit.verify_evidence()
    audit.log(user["username"], "verify_evidence", "", f"ok={res['ok']} checked={res['checked']}")
    return res


# ------------------------------------------------------------------ campaigns & links
@app.get("/api/campaigns")
def campaigns(user: dict = Depends(require("view"))):
    link = db.kv_get("linking", {}) or {}
    return {k: link.get(k) for k in ("campaigns", "flagged_identifiers", "stats", "computed_at", "seconds")}


@app.get("/api/campaigns/{camp_id}")
def campaign(camp_id: str, user: dict = Depends(require("view"))):
    link = db.kv_get("linking", {}) or {}
    c = next((x for x in link.get("campaigns", []) if x["id"] == camp_id), None)
    if not c:
        raise HTTPException(404, "campaign not found (campaign IDs can change after recomputation)")
    members = set(c["members"])
    near = {b["a"] for b in c["pending_bridges"]} | {b["b"] for b in c["pending_bridges"]}
    links = [l for l in link.get("links", []) if (l["a"] in members or l["b"] in members) and (
        (l["a"] in members and l["b"] in members) or l["status"] == "held") and l["tier"] != "weak"]
    nodes = []
    for cid in sorted(members | near):
        r = db.one("SELECT complaint_id, district, fraud_type_name, reported_at, narrative FROM complaints WHERE complaint_id=?", (cid,))
        if r:
            nodes.append({"id": cid, "member": cid in members, "district": r["district"], "fraud_type": r["fraud_type_name"],
                          "reported_at": r["reported_at"], "excerpt": (r["narrative"] or "")[:180]})
    webs = db.rows(f"SELECT DISTINCT w.id, w.url, w.domain FROM websites w JOIN website_complaints wc ON wc.website_id=w.id "
                   f"WHERE wc.complaint_id IN ({','.join('?' * len(members))})", sorted(members))
    return {"campaign": c, "nodes": nodes, "links": links, "websites": webs,
            "flagged": [f for f in link.get("flagged_identifiers", []) if any(m in members for g in f["groups"] for m in g["sample"])]}


LINK_UPSERT = ("INSERT INTO link_overrides(pair,action,username,ts,remarks) VALUES(?,?,?,?,?) ON CONFLICT(pair) DO UPDATE SET "
               "action=excluded.action, username=excluded.username, ts=excluded.ts, remarks=excluded.remarks")
IDENTIFIER_UPSERT = ("INSERT INTO identifier_overrides(key,action,username,ts,remarks) VALUES(?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                     "action=excluded.action, username=excluded.username, ts=excluded.ts, remarks=excluded.remarks")


class LinkOverride(BaseModel):
    a: str
    b: str
    action: str            # remove | confirm | clear
    remarks: str = ""


@app.post("/api/links/override")
def link_override(body: LinkOverride, user: dict = Depends(require("review"))):
    pair = "|".join(sorted([body.a, body.b]))
    if body.action == "clear":
        db.run("DELETE FROM link_overrides WHERE pair=?", (pair,))
    elif body.action in ("remove", "confirm"):
        db.run(LINK_UPSERT, (pair, body.action, user["username"], db.now(), body.remarks))
    else:
        raise HTTPException(400, "action must be remove, confirm or clear")
    audit.log(user["username"], f"link_{body.action}", pair, body.remarks)
    out = pipeline.recompute_campaigns(user["username"])
    return {"ok": True, "stats": out["stats"]}


class IdentifierOverride(BaseModel):
    key: str               # "type:value", as shown in flagged identifiers
    action: str            # genuine | shared | decoy | clear
    remarks: str = ""


@app.post("/api/identifiers/override")
def identifier_override(body: IdentifierOverride, user: dict = Depends(require("review"))):
    if body.action == "clear":
        db.run("DELETE FROM identifier_overrides WHERE key=?", (body.key,))
    elif body.action in ("genuine", "shared", "decoy"):
        if body.action == "shared" and config.load("linking")["evidence"].get(body.key.split(":", 1)[0], {}).get("kind") == "payment":
            raise HTTPException(400, "payment IDs can only be marked genuine or decoy")
        db.run(IDENTIFIER_UPSERT, (body.key, body.action, user["username"], db.now(), body.remarks))
    else:
        raise HTTPException(400, "action must be genuine, shared, decoy or clear")
    audit.log(user["username"], f"identifier_{body.action}", body.key, body.remarks)
    out = pipeline.recompute_campaigns(user["username"])
    return {"ok": True, "stats": out["stats"]}


class QuestionAnswer(BaseModel):
    answer: str            # same | different | exclude (exclude: shared phones and websites only)
    remarks: str = ""


@app.get("/api/questions")
def questions(user: dict = Depends(require("view"))):
    link = db.kv_get("linking", {}) or {}
    return {"questions": link.get("questions", []), "computed_at": link.get("computed_at")}


@app.post("/api/questions/{qid}/answer")
def answer_question(qid: str, body: QuestionAnswer, user: dict = Depends(require("review"))):
    """Store the officer's answer as ordinary overrides, so it can be reviewed and undone like any other."""
    link = db.kv_get("linking", {}) or {}
    q = next((x for x in link.get("questions", []) if x["id"] == qid), None)
    if not q:
        raise HTTPException(404, "question not found (it may already be answered; reload the list)")
    if body.answer not in answers_for(q):
        raise HTTPException(400, f"answer must be one of: {', '.join(answers_for(q))}")
    if q["kind"] == "identifier":
        db.run(IDENTIFIER_UPSERT, (q["key"], identifier_action(q, body.answer), user["username"], db.now(), body.remarks))
    else:
        pairs = q["pairs"][:1] if body.answer == "same" else q["pairs"]
        action = "confirm" if body.answer == "same" else "remove"
        db.many(LINK_UPSERT, [("|".join(sorted(p)), action, user["username"], db.now(), body.remarks) for p in pairs])
    audit.log(user["username"], f"question_{body.answer}", qid, db.j({"kind": q["kind"], "about": q["key"] or q["value"],
                                                                     "complaints": q["members"], "remarks": body.remarks}))
    out = pipeline.recompute_campaigns(user["username"])
    return {"ok": True, "stats": out["stats"]}


@app.post("/api/campaigns/recompute")
def recompute(user: dict = Depends(require("review"))):
    return pipeline.recompute_campaigns(user["username"])["stats"]


# ------------------------------------------------------------------ intelligence register
@app.get("/api/register")
def get_register(user: dict = Depends(require("view"))):
    return {"register": db.rows("SELECT * FROM register ORDER BY last_seen DESC LIMIT 2000"),
            "blacklist": db.rows("SELECT * FROM blacklist ORDER BY id DESC LIMIT 2000"),
            "feeds": db.rows("SELECT * FROM feeds"), "statuses": register.DOMAIN_STATUSES}


class RegisterIn(BaseModel):
    value: str
    kind: str = "domain"
    status: str
    category: str = ""
    action_detail: str = ""
    notes: str = ""


@app.post("/api/register")
def put_register(body: RegisterIn, user: dict = Depends(require("review"))):
    try:
        register.upsert_register(body.value, body.kind, body.status, body.category, f"officer:{user['username']}", body.action_detail, body.notes)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit.log(user["username"], "register_update", body.value, body.status)
    return {"ok": True}


@app.post("/api/blacklist/import")
async def import_blacklist(file: UploadFile = File(...), name: str = Form(...), confidence: float = Form(0.8),
                           status: str = Form("Confirmed Blacklisted"), reason: str = Form("authorised list"),
                           user: dict = Depends(require("review"))):
    text = (await file.read()).decode("utf-8", "replace")
    try:
        n = register.import_list(name, text, confidence, status, reason, user["username"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"imported": n}


@app.post("/api/feeds/refresh")
def feeds_refresh(user: dict = Depends(require("review"))):
    return register.refresh_feeds(user["username"])


@app.get("/api/infrastructure")
def infrastructure(user: dict = Depends(require("view"))):
    return pipeline.infrastructure_clusters()


@app.get("/api/domain/{domain:path}")
def domain_view(domain: str, user: dict = Depends(require("view"))):
    d = registrable(domain)
    return {"status": register.domain_status(d), "lookalikes": register.lookalikes(d),
            "intel": domain_intel.lookup(d), "history": domain_intel.history(d), "neighbours": domain_intel.infra_neighbours(d)}


# ------------------------------------------------------------------ notices
@app.post("/api/websites/{wid}/notice")
def draft_notice(wid: int, user: dict = Depends(require("review"))):
    try:
        return notices.generate(wid, user["username"])
    except notices.NotVerified as e:
        raise HTTPException(409, str(e))


@app.get("/api/notices")
def list_notices(user: dict = Depends(require("view"))):
    return db.rows("SELECT n.*, w.url FROM notices n JOIN websites w ON w.id=n.website_id ORDER BY n.id DESC")


class DecisionIn(BaseModel):
    decision: str
    remarks: str = ""


@app.post("/api/notices/{nid}/decision")
def notice_decision(nid: int, body: DecisionIn, user: dict = Depends(require("approve_notice"))):
    try:
        return notices.decide(nid, body.decision, user["username"], body.remarks)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/notices/{nid}/{fmt}")
def notice_file(nid: int, fmt: str, user: dict = Depends(require("view_evidence"))):
    n = db.one("SELECT * FROM notices WHERE id=?", (nid,))
    if not n or fmt not in ("docx", "pdf"):
        raise HTTPException(404, "not found")
    audit.log(user["username"], "download_notice", str(nid), fmt)
    path = config.abs_data(n[f"{fmt}_path"])
    media = "application/pdf" if fmt == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(path, media_type=media, filename=f"DRAFT_notice_{nid}.{fmt}")


# ------------------------------------------------------------------ monitoring
@app.post("/api/monitor/run")
def monitor_run(user: dict = Depends(require("capture"))):
    return {"job": pipeline.start_job("monitoring", monitor.run_all, user["username"])}


@app.get("/api/monitor/status")
def monitor_status(user: dict = Depends(require("view"))):
    return {"interval_minutes": int(config.settings().get("monitoring", {}).get("interval_minutes") or 0),
            "last": db.kv_get("last_monitor"), "demo": bool((config.settings().get("demo_hosts") or {}).get("enabled")),
            "demo_changed": bool(db.kv_get("demo_change")), "monitored": db.one("SELECT COUNT(*) n FROM websites WHERE monitored=1")["n"]}


@app.post("/api/demo/change")
def demo_change(user: dict = Depends(require("capture"))):
    """Demo only: switch one local replica to a later version, so monitoring has a real difference to find."""
    if not (config.settings().get("demo_hosts") or {}).get("enabled"):
        raise HTTPException(400, "replica sites are switched off")
    from mock_sites import server
    server.changed = not server.changed
    db.kv_set("demo_change", server.changed)
    audit.log(user["username"], "demo_change", "replica sites", f"changed={server.changed}")
    return {"changed": server.changed}


@app.get("/api/alerts")
def alerts(user: dict = Depends(require("view"))):
    return db.rows("SELECT a.*, w.url, w.domain FROM alerts a JOIN websites w ON w.id=a.website_id ORDER BY a.id DESC LIMIT 500")


@app.post("/api/alerts/{aid}/ack")
def ack(aid: int, user: dict = Depends(require("review"))):
    db.run("UPDATE alerts SET acknowledged=1 WHERE id=?", (aid,))
    audit.log(user["username"], "ack_alert", str(aid), "")
    return {"ok": True}


# ------------------------------------------------------------------ export
@app.get("/api/records")
def records(user: dict = Depends(require("view"))):
    return export.records()


@app.get("/api/export/records.csv")
def export_csv(user: dict = Depends(require("export"))):
    audit.log(user["username"], "export", "records.csv", "")
    return Response(export.to_csv(export.records()), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=vestige_records.csv"})


@app.get("/api/export/records.xlsx")
def export_xlsx(user: dict = Depends(require("export"))):
    audit.log(user["username"], "export", "records.xlsx", "")
    return Response(export.to_xlsx(export.records()), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=vestige_records.xlsx"})


# ------------------------------------------------------------------ admin
@app.get("/api/config")
def config_list(user: dict = Depends(require("view"))):
    return {"files": list(config.FILES), "editable": "edit_config" in user["permissions"]}


@app.get("/api/config/{name}")
def config_get(name: str, user: dict = Depends(require("view"))):
    if name not in config.FILES:
        raise HTTPException(404, "unknown config")
    return PlainTextResponse(config.raw(name))


class ConfigIn(BaseModel):
    text: str
    reassess: bool = True


@app.put("/api/config/{name}")
def config_put(name: str, body: ConfigIn, user: dict = Depends(require("edit_config"))):
    try:
        config.save(name, body.text)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"not saved: {e}")
    audit.log(user["username"], "edit_config", name, f"{len(body.text)} bytes")
    job = pipeline.start_job("re-assess after config change", pipeline.reassess_all, user["username"]) if body.reassess else None
    return {"ok": True, "job": job}


@app.get("/api/audit")
def audit_log(user: dict = Depends(require("view_audit"))):
    return {"verify": audit.verify_audit(), "entries": db.rows("SELECT * FROM audit ORDER BY id DESC LIMIT 1000")}


@app.get("/api/users")
def users(user: dict = Depends(require("manage_users"))):
    return {"users": db.rows("SELECT id, username, role, active, created_at FROM users"), "roles": config.settings()["roles"]}


class UserIn(BaseModel):
    username: str
    role: str


@app.post("/api/users")
def add_user(body: UserIn, user: dict = Depends(require("manage_users"))):
    try:
        pw = auth.create_user(body.username, body.role, actor=user["username"])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return {"username": body.username, "initial_password": pw}


@app.post("/api/users/{uid}/toggle")
def toggle_user(uid: int, user: dict = Depends(require("manage_users"))):
    db.run("UPDATE users SET active=1-active WHERE id=?", (uid,))
    audit.log(user["username"], "toggle_user", str(uid), "")
    return {"ok": True}


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    return JSONResponse({"detail": f"internal error: {type(exc).__name__}: {str(exc)[:300]}"}, status_code=500)


app.mount("/", StaticFiles(directory=str(config.ROOT / "web"), html=True), name="web")
