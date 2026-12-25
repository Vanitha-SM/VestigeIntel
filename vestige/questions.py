"""Rank the open questions an officer could answer, and preview what each answer would change.

The linker holds links it cannot settle alone. This module turns them into questions, tries every answer
with the linker's own decision step (Linker.decide), and puts the questions expected to change the
campaigns most first. Previews and the later recalculation share that code, so they agree.

Three kinds of question:
  identifier : do the complaints sharing this phone/portal/UPI belong to one operation, or is it shared?
  phrase     : two groups mention a name or code found nowhere else (a group name, code word or agent name).
               These words are never linking evidence by themselves; they only raise a question.
  script     : do two groups that only sound alike belong to one operation?

`likelihood` is a heuristic used for ordering (config/linking.yaml: questions), not a calibrated probability.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .linking import Linker, Overrides
    from .text import Corpus

Pair = tuple[str, str]
Evidence = dict[Pair, list[dict]]


def answers_for(question: dict) -> tuple[str, ...]:
    """'exclude' is offered separately only where it differs from 'different' (shared phones and websites)."""
    return ("same", "different", "exclude") if question["kind"] == "identifier" and not question["payment"] else ("same", "different")


def identifier_action(question: dict, answer: str) -> str:
    """The decision to store for an identifier question.

    'different' on a shared phone or website only stops it from linking on its own: complaints of the
    operation that really used it keep their other links. 'exclude' drops it as evidence everywhere.
    Payment IDs have no held links to settle, so 'different' excludes them, as before."""
    if answer == "same":
        return "genuine"
    return "decoy" if answer == "exclude" or question["payment"] else "shared"


def apply_answer(ov: Overrides, question: dict, answer: str) -> Overrides:
    """Return new overrides with the answer applied (the input is not modified)."""
    if answer not in answers_for(question):
        raise ValueError(f"answer must be one of: {', '.join(answers_for(question))}")
    if question["kind"] == "identifier":
        key, action = {question["key"]}, identifier_action(question, answer)
        sets = {"genuine": ov.genuine_identifiers - key, "shared": ov.shared_identifiers - key, "decoy": ov.decoy_identifiers - key}
        sets[action] = sets[action] | key
        return replace(ov, genuine_identifiers=sets["genuine"], shared_identifiers=sets["shared"], decoy_identifiers=sets["decoy"])
    if answer == "same":
        best = {tuple(question["pairs"][0])}      # one confirmed link is enough to join two groups
        return replace(ov, confirmed_pairs=ov.confirmed_pairs | best, removed_pairs=ov.removed_pairs - best)
    pairs = {tuple(p) for p in question["pairs"]}
    return replace(ov, removed_pairs=ov.removed_pairs | pairs, confirmed_pairs=ov.confirmed_pairs - pairs)


def open_questions(linker: Linker, evidence: Evidence, flagged: dict[str, dict], ov: Overrides, ids: list[str],
                   corpus: Corpus) -> tuple[list[dict], dict]:
    """List unanswered questions (unranked) and the current decision they are based on."""
    answered = ov.genuine_identifiers | ov.shared_identifiers | ov.decoy_identifiers
    now = linker.decide(evidence, flagged, ov, ids, corpus.sim)
    comp_of = {m: ci for ci, comp in enumerate(now["components"]) for m in comp}
    members: dict[str, set[str]] = defaultdict(set)
    for pair, evs in evidence.items():
        for e in evs:
            key = f'{e["type"]}:{e["value"]}'
            if key in flagged:
                members[key].update(pair)
    out = []
    for key, f in flagged.items():
        if key in answered or not members[key]:
            continue
        out.append({"id": _qid("identifier", key), "kind": "identifier", "key": key, "type": f["type"], "value": f["value"],
                    "payment": linker.kind(f["type"]) == "payment", "members": sorted(members[key]), "pairs": []})
    groups: dict[tuple[int, int], list[tuple[float, Pair]]] = defaultdict(list)
    for l in now["links"]:
        if l["status"] == "held" and l["rests_on"] == "script":
            a, b = l["a"], l["b"]
            groups[tuple(sorted((comp_of[a], comp_of[b])))].append((corpus.sim(a, b), (a, b)))
    phrases = _shared_phrases(now["components"], comp_of, corpus, linker.cfg["questions"])
    for x, y in sorted(groups.keys() | phrases.keys()):
        left, right = sorted((sorted(now["components"][x]), sorted(now["components"][y])))
        terms = phrases.get((x, y), [])
        if terms:
            using = {m for m in left + right if corpus.terms[m] & set(terms)}
            scored = [(corpus.sim(a, b), (min(a, b), max(a, b))) for a in left for b in right if {a, b} <= using]
            if any(p in ov.removed_pairs for _, p in scored):
                continue            # already answered "not the same"
        else:
            scored = groups[(x, y)]
        scored.sort(key=lambda t: (-t[0], t[1]))
        kind = "phrase" if terms else "script"
        out.append({"id": _qid(kind, left[0], right[0]), "kind": kind, "key": "", "type": "method", "value": ", ".join(terms),
                    "similarity": round(scored[0][0], 3), "members": sorted(left + right), "groups": [left, right],
                    "pairs": [list(p) for _, p in scored]})
    return out, now


def _shared_phrases(comps: list[list[str]], comp_of: dict[str, int], corpus: Corpus, cfg: dict) -> dict[tuple[int, int], list[str]]:
    """Names or codes used by exactly two groups and by nobody else, keyed by that pair of groups.

    Ordinary words are skipped: a word counts only if at least half its complaints write it like a name
    (capitalised inside a sentence) and it is not in questions.ignore_names."""
    minimum, ignore = cfg["min_phrase_complaints"], {w.lower() for w in cfg["ignore_names"]}
    as_name = Counter(w for found in corpus.names.values() for w in found)
    where: dict[str, Counter] = defaultdict(Counter)
    for cid, terms in corpus.terms.items():
        for t in terms:
            where[t][comp_of[cid]] += 1
    out: dict[tuple[int, int], list[str]] = defaultdict(list)
    for t, c in sorted(where.items(), key=lambda kv: (-sum(kv[1].values()), kv[0])):
        n = sum(c.values())
        if len(c) == 2 and n >= minimum and t not in ignore and 2 * as_name[t] >= n:
            out[tuple(sorted(c))].append(t)
    return out


def rank_questions(linker: Linker, evidence: Evidence, flagged: dict[str, dict], ov: Overrides, ids: list[str],
                   corpus: Corpus, category: dict[str, str]) -> list[dict]:
    """Open questions, most useful first, each with the effect of every answer. `category` maps complaint -> fraud type."""
    pool, now = open_questions(linker, evidence, flagged, ov, ids, corpus)
    cap = linker.cfg["questions"]["max_script_questions"]
    scripts = sorted((q for q in pool if q["kind"] == "script"),
                     key=lambda q: (-len(q["groups"][0]) * len(q["groups"][1]) * q["similarity"], q["id"]))
    out = []
    for q in [q for q in pool if q["kind"] != "script"] + scripts[:cap]:
        after = {a: linker.decide(evidence, flagged, apply_answer(ov, q, a), ids, corpus.sim) for a in answers_for(q)}
        effects = {a: _effect(now, r) for a, r in after.items()}
        q["likelihood"] = round(_likelihood(linker, q, after["different"]["components"], category), 2)
        q["usefulness"] = round(q["likelihood"] * _changed(effects["same"]) + (1 - q["likelihood"]) * _changed(effects["different"]), 2)
        if not any(_changed(effects[a]) or effects[a]["held_links_cleared"] for a in ("same", "different")):
            continue
        q["answers"] = effects
        q["why"] = _why(q, effects)
        out.append(q)
    out.sort(key=lambda q: (-q["usefulness"], -max(e["held_links_cleared"] for e in q["answers"].values()), q["id"]))
    return out


def _qid(*parts: str) -> str:
    return "Q-" + hashlib.sha256("|".join(parts).encode()).hexdigest()[:8].upper()


def _changed(effect: dict) -> int:
    return effect["pairs_joined"] + effect["pairs_split"]


def _likelihood(linker: Linker, q: dict, without: list[list[str]], category: dict[str, str]) -> float:
    """How plausible 'same operation' looks. An identifier bridging many otherwise separate groups needs
    every one of those joins to be right, so its likelihood falls with each extra group."""
    prior = linker.cfg["questions"]["likelihood"]
    if q["kind"] != "identifier":
        left, right = (Counter(category[m] for m in g).most_common(1)[0][0] for g in q["groups"])
        return prior[q["kind"]] * (1 if left == right else prior["other_fraud_type"])
    chosen = set(q["members"])
    joins = sum(1 for comp in without if chosen & set(comp)) - 1
    return prior["payment" if q["payment"] else "identifier"] ** max(1, joins)


def _effect(before: dict, after: dict) -> dict:
    old_of = {m: i for i, c in enumerate(before["components"]) for m in c}
    new_of = {m: i for i, c in enumerate(after["components"]) for m in c}

    def regroup(comps: list[list[str]], other: dict[str, int]) -> tuple[list[list[list[str]]], int]:
        changes, pairs = [], 0
        for comp in comps:
            parts = defaultdict(list)
            for m in comp:
                parts[other[m]].append(m)
            if len(parts) > 1:
                pairs += (len(comp) ** 2 - sum(len(p) ** 2 for p in parts.values())) // 2
                changes.append(sorted((sorted(p) for p in parts.values()), key=lambda p: (-len(p), p[0])))
        return changes, pairs

    merges, joined = regroup(after["components"], old_of)
    splits, split = regroup(before["components"], new_of)
    held = [sum(1 for l in d["links"] if l["status"] == "held") for d in (before, after)]
    return {"merges": merges, "splits": splits, "pairs_joined": joined, "pairs_split": split,
            "held_links_cleared": held[0] - held[1]}


def _why(q: dict, effects: dict) -> str:
    parts = []
    for answer, label in (("same", "same operation"), ("different", "not the same"), ("exclude", "decoy")):
        if answer not in effects:
            continue
        e = effects[answer]
        merged, split = sum(len(g) for g in e["merges"]), sum(len(g) for g in e["splits"])
        bits = ([f"merges {merged} groups into {len(e['merges'])}"] if merged else []) + \
               ([f"splits {len(e['splits'])} campaign(s) into {split} parts"] if split else [])
        parts.append(f"'{label}' {' and '.join(bits) if bits else 'keeps the campaigns as they are'}")
    return "; ".join(parts)
