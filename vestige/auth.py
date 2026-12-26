"""Local accounts, PBKDF2 password hashing, session cookies and role-based permissions (roles in settings.yaml)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from . import audit, config, db

ITER = 240_000


def _hash(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITER).hex()


def create_user(username: str, role: str, password: str | None = None, actor: str = "system") -> str:
    if role not in config.settings()["roles"]:
        raise ValueError(f"unknown role {role}")
    password = password or secrets.token_urlsafe(9)
    salt = secrets.token_hex(16)
    db.run("INSERT INTO users(username,role,pw_hash,salt,created_at) VALUES(?,?,?,?,?)", (username, role, _hash(password, salt), salt, db.now()))
    audit.log(actor, "create_user", username, f"role={role}")
    return password


def ensure_initial_users() -> list[tuple[str, str, str]] | None:
    if db.one("SELECT 1 FROM users LIMIT 1"):
        return None
    created = []
    for u, r in (("admin", "admin"), ("analyst", "analyst"), ("officer", "authorised_officer")):
        created.append((u, r, create_user(u, r)))
    path = config.data_dir() / "initial_credentials.txt"
    path.write_text("Initial Vestige Intel accounts (change or delete this file after first login)\n" +
                    "\n".join(f"{u:10} role={r:20} password={p}" for u, r, p in created) + "\n", encoding="utf-8")
    return created


class Locked(Exception):
    pass


def _locked(username: str) -> bool:
    """Too many wrong passwords in a row for this name, counted from the audit log. The same for names that do not exist, so it reveals nothing."""
    app = config.settings()["app"]
    since = (datetime.now(timezone.utc) - timedelta(minutes=int(app.get("lock_minutes", 15)))).isoformat()
    last = db.one("SELECT MAX(id) n FROM audit WHERE username=? AND action='login'", (username,))["n"] or 0
    n = db.one("SELECT COUNT(*) n FROM audit WHERE username=? AND action='login_failed' AND ts>? AND id>?", (username, since, last))["n"]
    return n >= int(app.get("max_failed_logins", 5))


def login(username: str, password: str) -> str | None:
    if _locked(username or "?"):
        audit.log(username or "?", "login_refused", "", "too many wrong passwords")
        raise Locked(f"Too many wrong passwords. Try again in {int(config.settings()['app'].get('lock_minutes', 15))} minutes.")
    u = db.one("SELECT * FROM users WHERE username=? AND active=1", (username,))
    if not u or not hmac.compare_digest(u["pw_hash"], _hash(password, u["salt"])):
        audit.log(username or "?", "login_failed", "", "")
        return None
    token = secrets.token_urlsafe(32)
    exp = datetime.now(timezone.utc) + timedelta(hours=int(config.settings()["app"].get("session_hours", 8)))
    db.run("INSERT INTO sessions(token,user_id,expires_at) VALUES(?,?,?)", (token, u["id"], exp.isoformat()))
    audit.log(username, "login", "", "")
    return token


def logout(token: str) -> None:
    db.run("DELETE FROM sessions WHERE token=?", (token,))


def user_for(token: str | None) -> dict | None:
    if not token:
        return None
    r = db.one("SELECT u.id, u.username, u.role, s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND u.active=1", (token,))
    if not r or datetime.fromisoformat(r["expires_at"]) < datetime.now(timezone.utc):
        return None
    r["permissions"] = config.settings()["roles"].get(r["role"], [])
    return r


def change_password(username: str, new: str) -> None:
    salt = secrets.token_hex(16)
    db.run("UPDATE users SET pw_hash=?, salt=? WHERE username=?", (_hash(new, salt), salt, username))
    audit.log(username, "change_password", username, "")
