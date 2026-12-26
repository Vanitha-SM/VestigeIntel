"""Officer confirmation of whose a detail is: the suspect's or the victim's.

The rules (and later a model) only propose an owner. With `ownership.confirmation` set in settings.yaml, a detail cannot link
complaints or appear in a notice until an officer has confirmed that it is the suspect's:
  none    proposals are used directly for linking, except where an officer has decided otherwise; notices still need confirmation
  people  phones, payment IDs, accounts, e-mails and social handles need confirmation; website domains do not
  all     domains need it too
Decisions are kept apart from the extracted details, so processing a complaint again does not lose them.
"""
from __future__ import annotations

from . import audit, config, db
from .linking import LINK_TYPES
from .normalize import canonical

MODES = ("none", "people", "all")
ROLES = ("suspect", "complainant", "reference")          # reference: neither side's, such as a real helpline


def mode() -> str:
    return str((config.settings().get("ownership") or {}).get("confirmation") or "none")


def needs_confirmation(kind: str) -> bool:
    return mode() == "all" or (mode() == "people" and kind != "domain")


def _kind(kind: str) -> str:
    return "phone" if kind == "whatsapp" else kind          # one number, whichever app it was used on


def record(scope: str, kind: str, value: str, role: str, verified: bool, username: str) -> None:
    """Store one decision. `scope` is a complaint ID, or "website:<id>" for an identifier shown on a captured page."""
    db.run("INSERT INTO ownership(scope,type,value,role,verified,username,ts) VALUES(?,?,?,?,?,?,?) ON CONFLICT(scope,type,value) DO UPDATE SET "
           "role=excluded.role, verified=excluded.verified, username=excluded.username, ts=excluded.ts",
           (scope, _kind(kind), canonical(value), role, int(verified), username, db.now()))


def decide(kind: str, value: str, role: str, username: str, complaint_ids: list[str] | None = None, website_id: int | None = None) -> int:
    """Confirm the owner of one value in the named complaints (all that contain it by default) or on one website."""
    if role not in ROLES:
        raise ValueError(f"role must be one of: {', '.join(ROLES)}")
    if website_id is not None:
        record(f"website:{website_id}", "page", value, role, True, username)
        done = 1
    else:
        found = [r for r in db.rows("SELECT id, complaint_id, type, normalized FROM indicators WHERE normalized=? AND role!='reference'", (value,))
                 if _kind(r["type"]) == _kind(kind) and (complaint_ids is None or r["complaint_id"] in complaint_ids)]
        for r in found:
            record(r["complaint_id"], kind, value, role, True, username)
            db.run("UPDATE indicators SET role=?, verified=1 WHERE id=?", (role, r["id"]))
        done = len({r["complaint_id"] for r in found})
    if not done:
        raise LookupError("no complaint contains this detail")
    audit.log(username, "confirm_owner", f"{kind}:{value}", f"owner={role} " + (f"website={website_id}" if website_id is not None else f"complaints={done}"))
    return done


def reapply(complaint_id: str) -> None:
    """Put officers' earlier decisions back after a complaint was processed again."""
    kept = {(r["type"], r["value"]): r for r in db.rows("SELECT * FROM ownership WHERE scope=?", (complaint_id,))}
    if kept:
        for i in db.rows("SELECT id, type, normalized FROM indicators WHERE complaint_id=?", (complaint_id,)):
            if r := kept.get((_kind(i["type"]), canonical(i["normalized"]))):
                db.run("UPDATE indicators SET role=?, verified=? WHERE id=?", (r["role"], r["verified"], i["id"]))


def usable(indicators: list[dict]) -> list[dict]:
    """The details that may link complaints under the current setting."""
    if mode() == "none":
        return indicators
    ok = {(r["scope"], r["type"], r["value"]) for r in db.rows("SELECT scope,type,value FROM ownership WHERE role='suspect' AND verified=1")}
    return [i for i in indicators if not needs_confirmation(i["type"]) or (i["complaint_id"], _kind(i["type"]), canonical(i["normalized"])) in ok]


def queue(limit: int = 200) -> dict:
    """Values still waiting for an officer, most-shared first: those are the ones that can link complaints."""
    decided = {(r["scope"], r["type"], r["value"]) for r in db.rows("SELECT scope,type,value FROM ownership")}
    waiting: dict[tuple[str, str], dict] = {}
    for i in db.rows("SELECT complaint_id, type, normalized, role, source, context FROM indicators WHERE role!='reference' AND verified=1 ORDER BY id"):
        kind = _kind(i["type"])
        if kind not in LINK_TYPES or (mode() != "all" and kind == "domain") or (i["complaint_id"], kind, canonical(i["normalized"])) in decided:
            continue
        item = waiting.setdefault((kind, i["normalized"]), {"type": kind, "value": i["normalized"], "complaints": {}, "proposed": set()})
        item["complaints"].setdefault(i["complaint_id"], i["context"] if i["source"] == "narrative" else f"entered in the form as {i['source']}")
        item["proposed"].add("complainant" if i["role"] == "complainant" else "suspect")
    ranked = sorted(waiting.values(), key=lambda x: (-len(x["complaints"]), x["type"], x["value"]))
    return {"mode": mode(), "shared": sum(len(x["complaints"]) > 1 for x in ranked), "single": sum(len(x["complaints"]) == 1 for x in ranked),
            "items": [{**x, "proposed": sorted(x["proposed"]), "complaints": [{"id": c, "context": t} for c, t in x["complaints"].items()]} for x in ranked[:limit]]}


def for_notice(website_id: int, identifiers: list[str]) -> tuple[list[str], list[str]]:
    """(confirmed as the suspect's, withheld), whatever the linking setting: a notice never carries an unconfirmed detail.

    A value confirmed as the victim's or as neither side's is always withheld.
    """
    scopes = [f"website:{website_id}"] + [r["complaint_id"] for r in db.rows("SELECT complaint_id FROM website_complaints WHERE website_id=?", (website_id,))]
    owners: dict[str, set[str]] = {}
    for r in db.rows(f"SELECT value, role FROM ownership WHERE verified=1 AND scope IN ({','.join('?' * len(scopes))})", scopes):
        owners.setdefault(r["value"], set()).add(r["role"])
    ok = [i for i in identifiers if owners.get(canonical(i)) == {"suspect"}]
    return ok, [i for i in identifiers if i not in ok]
