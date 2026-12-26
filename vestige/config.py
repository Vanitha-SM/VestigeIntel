"""Configuration loading. Every YAML file in config/ is reloadable at runtime."""
from __future__ import annotations

import threading
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
_cache: dict[str, Any] = {}
_lock = threading.Lock()

FILES = ("settings", "linking", "scoring", "payment_flags", "categories", "known_legit", "notice_templates")


def load(name: str) -> dict:
    with _lock:
        if name not in _cache:
            path = CONFIG_DIR / f"{name}.yaml"
            _cache[name] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return _cache[name]


def reload() -> None:
    with _lock:
        _cache.clear()


LINKING_KEYS = {
    "decoy": ("hold_shared_pages", "corroborating_similarity", "mixed_min_complaints", "mixed_share"),
    "method_similarity": ("min_similarity", "attach_min_campaign", "attach_min_matches"),
    "questions": ("max_script_questions", "min_phrase_complaints", "ignore_names", "likelihood"),
}
REQUIRED = {
    "settings": ["app", "network", "planner", "roles"],
    "linking": ["tiers", "evidence", "specificity", "method_similarity", "decoy", "questions"],
    "scoring": ["groups", "levels", "low_needs", "rules"],
    "payment_flags": ["levels", "full", "flags"],
    "categories": ["website_types", "fraud_types"],
    "known_legit": [],
    "notice_templates": ["opening", "opening_status", "watermark", "header", "authority_block", "type_grounds"],
}


def validate(name: str, parsed: dict) -> None:
    """Reject edits that would break the application (missing sections, bad rules, unsafe demo target)."""
    from urllib.parse import urlsplit
    missing = [k for k in REQUIRED.get(name, []) if k not in parsed]
    if missing:
        raise ValueError(f"missing required section(s): {', '.join(missing)}")
    if name == "settings":
        roles = parsed["roles"]
        if not isinstance(roles, dict) or not all(isinstance(v, list) and all(isinstance(p, str) for p in v) for v in roles.values()):
            raise ValueError("roles must map each role name to a list of permission strings")
        if not any("edit_config" in v for v in roles.values()):
            raise ValueError("at least one role must keep the edit_config permission")
        demo = parsed.get("demo_hosts") or {}
        if demo.get("enabled"):
            host = (urlsplit(str(demo.get("base_url", ""))).hostname or "").lower()
            if host not in ("127.0.0.1", "localhost", "::1"):
                raise ValueError("demo_hosts.base_url must point to the local replica server (loopback only)")
    if name == "settings" and (parsed.get("ownership") or {}).get("confirmation", "none") not in ("none", "people", "all"):
        raise ValueError("ownership.confirmation must be none, people or all")
    if name == "linking":
        gaps = [f"{section}.{key}" for section, keys in LINKING_KEYS.items() for key in keys if key not in (parsed[section] or {})]
        if gaps:
            raise ValueError(f"missing linking setting(s): {', '.join(gaps)}")
    if name in ("scoring", "payment_flags"):
        from . import rules
        items = parsed["rules"] if name == "scoring" else parsed["flags"]
        ids = set()
        for r in items:
            for key in ("id", "name", "when"):
                if key not in r:
                    raise ValueError(f"rule {r.get('id', '?')} is missing '{key}'")
            if r["id"] in ids:
                raise ValueError(f"duplicate rule id {r['id']}")
            ids.add(r["id"])
            if name == "scoring" and r.get("group") not in parsed["groups"]:
                raise ValueError(f"rule {r['id']} uses unknown group {r.get('group')}")
            try:
                rules.validate_condition(r["when"])
            except ValueError as e:
                raise ValueError(f"rule {r['id']}: {e}")
    if name == "payment_flags" and not (isinstance(parsed["full"], (int, float)) and parsed["full"] > 0):
        raise ValueError("full must be a number above 0")
    if name == "scoring":
        from . import rules
        for g, x in parsed["groups"].items():
            if not isinstance(x, dict) or not all(isinstance(x.get(k), (int, float)) for k in ("most", "full")) or not 0 < x["most"] <= 1 or x["full"] <= 0:
                raise ValueError(f"group {g} needs most (above 0, at most 1) and full (above 0)")
        for fl in parsed.get("floors", []) or []:
            try:
                rules.validate_condition(fl["when"])
            except (ValueError, KeyError) as e:
                raise ValueError(f"floor {fl.get('id', '?')}: {e}")
    if name == "settings":
        for p in ((parsed.get("llm") or {}).get("types") or {}).get("instruction_patterns") or []:
            try:
                re.compile(p)
            except (re.error, TypeError) as e:
                raise ValueError(f"llm.types.instruction_patterns: {p!r}: {e}")
    if name == "notice_templates":
        grounds = parsed["type_grounds"]
        if not isinstance(grounds, dict) or not all(isinstance(v, str) and v.strip() for v in grounds.values()):
            raise ValueError("type_grounds must give one sentence for each website type id")
    if name == "categories":
        for kind in ("website_types", "fraud_types"):
            for c in parsed[kind]:
                if "id" not in c or "name" not in c:
                    raise ValueError(f"every {kind} entry needs id and name")


def save(name: str, text: str) -> None:
    """Validate YAML then persist it atomically (used by the admin config editor)."""
    import os
    if name not in FILES:
        raise ValueError(f"unknown config file {name}")
    parsed = yaml.safe_load(text)
    if not isinstance(parsed, dict):
        raise ValueError("config must be a YAML mapping")
    validate(name, parsed)
    target = CONFIG_DIR / f"{name}.yaml"
    tmp = target.with_suffix(".yaml.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    reload()


def raw(name: str) -> str:
    return (CONFIG_DIR / f"{name}.yaml").read_text(encoding="utf-8")


def settings() -> dict:
    return load("settings")


def data_dir() -> Path:
    import os
    override = os.environ.get("VESTIGE_DATA_DIR")
    d = Path(override) if override else ROOT / settings()["app"].get("data_dir", "data")
    d.mkdir(parents=True, exist_ok=True)
    return d


def rel_data(path: str | Path) -> str:
    """Store paths relative to the data directory so the folder can be moved or archived."""
    p = Path(path)
    try:
        return p.resolve().relative_to(data_dir().resolve()).as_posix()
    except ValueError:
        return str(p)


def abs_data(path: str | None) -> Path | None:
    if not path:
        return None
    p = Path(path)
    return p if p.is_absolute() else data_dir() / p


def known() -> dict:
    return load("known_legit")
