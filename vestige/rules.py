"""Tiny declarative rule engine so new red flags are added in YAML, not code.

Condition forms:
  {fact: a.b, op: lt|lte|gt|gte|eq|ne|in|contains|truthy|falsy, value: X}
  {all: [cond, ...]}   {any: [cond, ...]}   {not: cond}
A fact that is missing (None) makes comparison conditions false; applicability is
decided separately by `requires`.
"""
from __future__ import annotations

import re
from typing import Any

_MISSING = object()


def get(facts: dict, key: str, default: Any = None) -> Any:
    return facts.get(key, default)


OPS = {"lt", "lte", "gt", "gte", "eq", "ne", "in", "contains", "truthy", "falsy"}


def validate_condition(cond) -> None:
    """Raise ValueError for malformed conditions (used before saving edited rules)."""
    if not isinstance(cond, dict):
        raise ValueError(f"condition must be a mapping, got {cond!r}")
    if "all" in cond or "any" in cond:
        items = cond.get("all", cond.get("any"))
        if not isinstance(items, list) or not items:
            raise ValueError("all/any need a non-empty list")
        for c in items:
            validate_condition(c)
        return
    if "not" in cond:
        return validate_condition(cond["not"])
    if "fact" not in cond:
        raise ValueError(f"condition needs 'fact': {cond!r}")
    op = cond.get("op", "truthy")
    if op not in OPS:
        raise ValueError(f"unknown operator '{op}' (allowed: {', '.join(sorted(OPS))})")
    if op not in ("truthy", "falsy") and "value" not in cond:
        raise ValueError(f"operator '{op}' needs a value")


def evaluate(cond: dict, facts: dict) -> bool:
    if "all" in cond:
        return all(evaluate(c, facts) for c in cond["all"])
    if "any" in cond:
        return any(evaluate(c, facts) for c in cond["any"])
    if "not" in cond:
        return not evaluate(cond["not"], facts)
    v = facts.get(cond["fact"])
    op, target = cond.get("op", "truthy"), cond.get("value")
    if op == "truthy":
        return bool(v)
    if op == "falsy":
        return v is not None and not v
    if v is None:
        return False
    try:
        if op == "lt":
            return v < target
        if op == "lte":
            return v <= target
        if op == "gt":
            return v > target
        if op == "gte":
            return v >= target
        if op == "eq":
            return v == target
        if op == "ne":
            return v != target
        if op == "in":
            return v in target
        if op == "contains":
            return target in v
    except TypeError:
        return False
    raise ValueError(f"unknown op {op}")


def applicable(rule: dict, facts: dict) -> bool:
    return all(facts.get(k) is not None for k in rule.get("requires", []))


def render(template: str, facts: dict) -> str:
    def sub(m: re.Match) -> str:
        v = facts.get(m.group(1))
        if isinstance(v, (list, tuple)):
            return ", ".join(str(x) for x in v)
        return "?" if v is None else str(v)
    return re.sub(r"\{([a-zA-Z0-9_.]+)\}", sub, template or "")


def run_rules(rules: list[dict], facts: dict) -> dict:
    fired, passed, unassessed = [], [], []
    for r in rules:
        item = {"id": r["id"], "name": r["name"], "weight": float(r.get("weight", 1)), "group": r.get("group")}
        if not applicable(r, facts):
            item["missing"] = [k for k in r.get("requires", []) if facts.get(k) is None]
            unassessed.append(item)
        elif evaluate(r["when"], facts):
            item["reason"] = render(r.get("reason", ""), facts)
            fired.append(item)
        else:
            passed.append(item)
    return {"fired": fired, "passed": passed, "unassessed": unassessed}


def level_for(percent: float, levels: dict) -> str:
    chosen = None
    for name, lower in sorted(levels.items(), key=lambda kv: kv[1]):
        if percent >= lower:
            chosen = name
    return chosen or next(iter(levels))
