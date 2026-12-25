"""Append-only, hash-chained audit log and evidence register.

Each row stores the hash of the previous row, so editing or deleting any row breaks
verification from that point on (tamper evidence, not tamper prevention).
Appends are serialised (thread lock + SQLite IMMEDIATE transaction) so concurrent writers
can never fork the chain.
"""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from . import db

GENESIS = "0" * 64
_append_lock = threading.Lock()


def _append(sql_last: str, insert_sql: str, build) -> None:
    """Read the chain head and insert the next row atomically. build(prev) -> insert params."""
    with _append_lock:
        c = db.conn()
        c.execute("BEGIN IMMEDIATE")
        try:
            last = c.execute(sql_last).fetchone()
            prev = last[0] if last else GENESIS
            c.execute(insert_sql, build(prev))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _chain(prev: str, *parts: str) -> str:
    return sha256_bytes("|".join((prev,) + tuple(str(p) for p in parts)).encode("utf-8"))


def log(username: str, action: str, target: str = "", detail: str = "") -> None:
    ts = db.now()

    def build(prev):
        return (ts, username, action, target, detail, prev, _chain(prev, ts, username, action, target, detail))
    _append("SELECT hash FROM audit ORDER BY id DESC LIMIT 1",
            "INSERT INTO audit(ts,username,action,target,detail,prev_hash,hash) VALUES(?,?,?,?,?,?,?)", build)


def verify_audit() -> dict:
    prev = GENESIS
    for r in db.rows("SELECT * FROM audit ORDER BY id"):
        expect = _chain(prev, r["ts"], r["username"], r["action"], r["target"], r["detail"])
        if r["prev_hash"] != prev or r["hash"] != expect:
            return {"ok": False, "broken_at": r["id"]}
        prev = r["hash"]
    return {"ok": True, "head": prev}


def register_evidence(kind: str, path: str, website_id: int | None, capture_id: int | None) -> str:
    from . import config
    digest = sha256_file(path)
    ts = db.now()
    rel = config.rel_data(path)

    def build(prev):
        return (ts, kind, rel, digest, website_id, capture_id, prev, _chain(prev, ts, kind, Path(path).name, digest))
    _append("SELECT chain_hash FROM evidence ORDER BY id DESC LIMIT 1",
            "INSERT INTO evidence(ts,kind,path,sha256,website_id,capture_id,prev_hash,chain_hash) VALUES(?,?,?,?,?,?,?,?)", build)
    return digest


def verify_evidence() -> dict:
    """Re-hash every stored file and re-walk the chain."""
    from . import config
    prev, problems = GENESIS, []
    items = db.rows("SELECT * FROM evidence ORDER BY id")
    for r in items:
        expect = _chain(prev, r["ts"], r["kind"], Path(r["path"]).name, r["sha256"])
        if r["prev_hash"] != prev or r["chain_hash"] != expect:
            problems.append({"id": r["id"], "problem": "chain broken"})
        p = config.abs_data(r["path"])
        if not p.exists():
            problems.append({"id": r["id"], "problem": "file missing", "path": str(p)})
        elif sha256_file(p) != r["sha256"]:
            problems.append({"id": r["id"], "problem": "file modified", "path": str(p)})
        prev = r["chain_hash"]
    return {"ok": not problems, "checked": len(items), "problems": problems}
