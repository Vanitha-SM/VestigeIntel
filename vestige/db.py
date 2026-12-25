"""SQLite storage. One file, no server: easy to back up and hand over."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, role TEXT NOT NULL,
  pw_hash TEXT NOT NULL, salt TEXT NOT NULL, active INTEGER DEFAULT 1, created_at TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires_at TEXT);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY, ts TEXT, username TEXT, action TEXT, target TEXT, detail TEXT,
  prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS batches(
  id INTEGER PRIMARY KEY, filename TEXT, sha256 TEXT, ingested_at TEXT, rows INTEGER,
  imported INTEGER, skipped INTEGER, problems TEXT, column_map TEXT, username TEXT);
CREATE TABLE IF NOT EXISTS complaints(
  complaint_id TEXT PRIMARY KEY, batch_id INTEGER, reported_at TEXT, district TEXT,
  category_reported TEXT, narrative TEXT, complainant TEXT, suspect TEXT,
  fraud_type TEXT, fraud_type_name TEXT, fraud_type_score REAL, masked_narrative TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS indicators(
  id INTEGER PRIMARY KEY, complaint_id TEXT, type TEXT, value TEXT, normalized TEXT,
  role TEXT, source TEXT, method TEXT, start INTEGER, end INTEGER, context TEXT,
  verified INTEGER DEFAULT 1, note TEXT);
CREATE INDEX IF NOT EXISTS ix_ind_norm ON indicators(type, normalized);
CREATE INDEX IF NOT EXISTS ix_ind_c ON indicators(complaint_id);
CREATE TABLE IF NOT EXISTS register(
  value TEXT, kind TEXT, status TEXT, category TEXT, source TEXT, first_seen TEXT, last_seen TEXT,
  action_detail TEXT, notes TEXT, PRIMARY KEY(value, kind));
CREATE TABLE IF NOT EXISTS blacklist(
  id INTEGER PRIMARY KEY, value TEXT, kind TEXT, source TEXT, listed_at TEXT, reason TEXT,
  confidence REAL, status TEXT);
CREATE INDEX IF NOT EXISTS ix_bl ON blacklist(value);
CREATE TABLE IF NOT EXISTS feeds(name TEXT PRIMARY KEY, url TEXT, kind TEXT, confidence REAL, last_refresh TEXT, count INTEGER);
CREATE TABLE IF NOT EXISTS websites(
  id INTEGER PRIMARY KEY, url TEXT UNIQUE, domain TEXT, created_at TEXT, monitored INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS website_complaints(website_id INTEGER, complaint_id TEXT, PRIMARY KEY(website_id, complaint_id));
CREATE TABLE IF NOT EXISTS captures(
  id INTEGER PRIMARY KEY, website_id INTEGER, ts TEXT, mode TEXT, profile TEXT, requested_url TEXT,
  final_url TEXT, status_code INTEGER, redirect_chain TEXT, title TEXT, text_excerpt TEXT,
  html_path TEXT, html_sha256 TEXT, screenshot_path TEXT, screenshot_sha256 TEXT, failure_reason TEXT,
  elements TEXT, kit TEXT, payment TEXT, planner_log TEXT, followups TEXT, ip TEXT);
CREATE TABLE IF NOT EXISTS domain_intel(domain TEXT PRIMARY KEY, ts TEXT, source TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS intel_history(id INTEGER PRIMARY KEY, domain TEXT, ts TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS assessments(
  id INTEGER PRIMARY KEY, website_id INTEGER, ts TEXT, facts TEXT, risk TEXT, payment TEXT,
  classification TEXT, llm TEXT, current INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY, target_type TEXT, target_id TEXT, username TEXT, ts TEXT,
  decision TEXT, value TEXT, remarks TEXT, evidence TEXT);
CREATE TABLE IF NOT EXISTS ownership(
  scope TEXT, type TEXT, value TEXT, role TEXT, verified INTEGER, username TEXT, ts TEXT, PRIMARY KEY(scope, type, value));
CREATE TABLE IF NOT EXISTS link_overrides(pair TEXT PRIMARY KEY, action TEXT, username TEXT, ts TEXT, remarks TEXT);
CREATE TABLE IF NOT EXISTS identifier_overrides(key TEXT PRIMARY KEY, action TEXT, username TEXT, ts TEXT, remarks TEXT);
CREATE TABLE IF NOT EXISTS evidence(
  id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, path TEXT, sha256 TEXT, website_id INTEGER,
  capture_id INTEGER, prev_hash TEXT, chain_hash TEXT);
CREATE TABLE IF NOT EXISTS notices(
  id INTEGER PRIMARY KEY, website_id INTEGER, ts TEXT, created_by TEXT, status TEXT,
  docx_path TEXT, pdf_path TEXT, docx_sha256 TEXT, pdf_sha256 TEXT, decided_by TEXT, decided_at TEXT, remarks TEXT);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY, website_id INTEGER, ts TEXT, kind TEXT, severity TEXT, detail TEXT, acknowledged INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
"""

_local = threading.local()
_init_lock = threading.Lock()
_initialised: set[str] = set()


def db_path() -> Path:
    override = os.environ.get("VESTIGE_DB")
    return Path(override) if override else config.data_dir() / "vestige.db"


def conn() -> sqlite3.Connection:
    path = str(db_path())
    c = getattr(_local, "conn", None)
    if c is None or getattr(_local, "path", None) != path:
        c = sqlite3.connect(path, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        _local.conn, _local.path = c, path
        with _init_lock:
            if path not in _initialised:
                c.executescript(SCHEMA)
                _initialised.add(path)
    return c


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def rows(sql: str, args: Iterable[Any] = ()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, tuple(args)).fetchall()]


def one(sql: str, args: Iterable[Any] = ()) -> dict | None:
    r = conn().execute(sql, tuple(args)).fetchone()
    return dict(r) if r else None


def run(sql: str, args: Iterable[Any] = ()) -> int:
    c = conn()
    cur = c.execute(sql, tuple(args))
    c.commit()
    return cur.lastrowid


def many(sql: str, seq: Iterable[Iterable[Any]]) -> None:
    c = conn()
    c.executemany(sql, [tuple(s) for s in seq])
    c.commit()


def j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def unj(v: str | None, default: Any = None) -> Any:
    if v in (None, ""):
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def kv_get(key: str, default: Any = None) -> Any:
    r = one("SELECT value FROM kv WHERE key=?", (key,))
    return unj(r["value"], default) if r else default


def kv_set(key: str, value: Any) -> None:
    run("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, j(value)))
