"""Evidence-explained campaign linking.

Novel parts, in order of how they change the result compared with connected components:
 1. Each link is weighted by evidence TYPE and SPECIFICITY. Known helplines, platform domains and
    common infrastructure (CDN IPs, mass-hosting nameservers) count for little.
 2. Repeated PAYMENT identifiers stay strong however often they recur.
 3. An identifier that joins complaints with clearly different narratives is FLAGGED as a possible
    shared/decoy contact. It is not down-weighted. But a link that rests only on flagged identifiers
    merges campaigns only when corroborated (endpoints already joined by other evidence, or the same
    narrative script). Otherwise it is HELD as a pending-review bridge for the officer to release or
    reject. Payment identifiers are flagged for information but never held.
 4. Tiers: one strong identifier -> "suspected"; two independent evidence kinds -> "strong".
 5. Kit DNA (site fingerprints), look-alike sibling domains and identifier-masked narrative
    similarity follow operations that rotate their UPI IDs, phones and domains.
 6. Links that rest only on similar wording are held for review; a lone complaint may still join one
    established campaign when several of its members tell the same story.
 7. Officers can remove any link or mark any identifier as genuine, shared (never links alone) or decoy
    (ignored everywhere); campaigns recompute.
    questions.py ranks what to ask them first and previews each answer.

The engine is pure (no DB) so bench/ can evaluate it against baselines on synthetic data.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from . import config
from .lookalike import siblings
from .text import Corpus

HUMAN = {
    "upi": "UPI ID", "bank_account": "bank account", "crypto_wallet": "crypto wallet", "payment_link": "payment link",
    "phone": "phone", "whatsapp": "WhatsApp", "email": "email", "telegram": "Telegram", "instagram": "Instagram",
    "facebook": "Facebook", "social_handle": "social handle", "domain": "domain", "url": "URL", "lookalike_sibling": "look-alike domains",
    "kit_exact": "identical site kit", "kit_near": "similar site kit", "method": "same narrative script",
    "ip": "hosting IP", "nameserver_set": "nameserver set", "cert_fingerprint": "TLS certificate",
}


LINK_TYPES = {"upi", "bank_account", "crypto_wallet", "payment_link", "phone", "whatsapp", "email", "telegram",
              "instagram", "facebook", "social_handle", "domain"}


@dataclass
class Item:
    id: str
    text: str
    category: str = "other"
    # (evidence type, normalized value) or (type, value, source_domain) for site-derived attributes
    # (kit, ip, nameserver_set, cert_fingerprint). Derived attributes only link complaints that reached
    # them through DIFFERENT domains: a shared domain already explains identical hosting.
    identifiers: list[tuple] = field(default_factory=list)


@dataclass
class Overrides:
    removed_pairs: set[tuple[str, str]] = field(default_factory=set)
    confirmed_pairs: set[tuple[str, str]] = field(default_factory=set)
    decoy_identifiers: set[str] = field(default_factory=set)      # "type:value" -> excluded from linking
    shared_identifiers: set[str] = field(default_factory=set)     # "type:value" -> never links alone, still supports other evidence
    genuine_identifiers: set[str] = field(default_factory=set)    # "type:value" -> never causes a hold


def _pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def _kit_similarity(a: str, b: str) -> float:
    """Kit fingerprints are 64-bit simhashes in hex; similarity = 1 - hamming/64."""
    try:
        x = int(a, 16) ^ int(b, 16)
    except ValueError:
        return 1.0 if a == b else 0.0
    return 1 - bin(x).count("1") / 64


class Linker:
    def __init__(self, cfg: dict | None = None, known: dict | None = None):
        self.cfg = cfg or config.load("linking")
        k = known or config.known()
        self.helplines = set(k.get("helplines", []))
        self.platforms = set(k.get("platform_domains", []))
        self.cdn_ip = tuple(k.get("cdn_ip_prefixes", []))
        self.cdn_ns = tuple(k.get("cdn_ns_suffixes", []))

    # ---------------------------------------------------------------- weights
    def weight(self, etype: str, value: str, ip_domain_count: dict | None = None) -> tuple[float, str]:
        ev = self.cfg["evidence"].get(etype)
        if not ev:
            return 0.0, ""
        sp = self.cfg["specificity"]
        w = float(ev["weight"])
        if etype in ("phone", "whatsapp") and (value in self.helplines or value.lstrip("+91") in self.helplines):
            return sp["known_legit_weight"], "known helpline"
        if etype in ("domain", "url") and any(value == p or value.endswith("." + p) or f"//{p}" in value for p in self.platforms):
            return sp["known_legit_weight"], "platform domain"
        if etype == "ip":
            if value.startswith(self.cdn_ip):
                return sp["common_infra_weight"], "CDN / proxy IP"
            if ip_domain_count and ip_domain_count.get(value, 0) > sp["shared_hosting_domains"]:
                return sp["common_infra_weight"], "shared hosting IP"
        if etype == "nameserver_set" and all(any(s in ns for s in self.cdn_ns) for ns in value.split("|") if ns):
            return sp["common_infra_weight"], "mass-hosting nameservers"
        return w, ""

    def kind(self, etype: str) -> str:
        return self.cfg["evidence"].get(etype, {}).get("kind", "other")

    # ------------------------------------------------------------------- core
    def run(self, items: list[Item], overrides: Overrides | None = None, ip_domain_count: dict | None = None,
            with_questions: bool = False) -> dict:
        ov = overrides or Overrides()
        tiers, by_id, ids = self.cfg["tiers"], {it.id: it for it in items}, [it.id for it in items]
        evidence, flagged, corpus = self.gather(items, ov, ip_domain_count)
        # 4-5. score, tier, and decide which links merge, which are held for an officer
        decided = self.decide(evidence, flagged, ov, ids, corpus.sim)
        links = []
        for d in decided["links"]:
            evs = d["evs"]
            links.append({
                "a": d["a"], "b": d["b"], "score": round(d["score"], 3), "tier": d["tier"], "status": d["status"], "hold_reason": d["reason"],
                "kinds": sorted({e["kind"] for e in evs if e["weight"] >= tiers["min_kind_weight"]}),
                "evidence": sorted(evs, key=lambda e: -e["weight"]),
                "narrative_similarity": round(corpus.sim(d["a"], d["b"]), 3),
                "explanation": _explain(evs, d["tier"], d["score"]), "confirmed": bool(d.get("confirmed")),
            })

        # 6. campaigns = connected components over active suspected/strong links
        usable = [l for l in links if l["status"] == "active" and (l["tier"] != "weak" or l["confirmed"])]
        comps = _components(ids, [(l["a"], l["b"]) for l in usable])
        member_of = {m: ci for ci, comp in enumerate(comps) for m in comp}
        campaigns = []
        for ci, comp in enumerate(comps):
            if len(comp) < 2:
                continue
            cl = [l for l in usable if member_of[l["a"]] == ci]
            held = [l for l in links if l["status"] == "held" and (member_of.get(l["a"]) == ci or member_of.get(l["b"]) == ci)]
            shared_ids = Counter()
            for l in cl:
                for e in l["evidence"]:
                    if e["type"] not in ("method", "kit_near", "lookalike_sibling") and e["weight"] >= tiers["min_kind_weight"]:
                        shared_ids[(e["type"], e["value"])] += 1
            rotating = defaultdict(set)
            for m in comp:
                for ident in by_id[m].identifiers:
                    t, v = ident[0], ident[1]
                    if t in ("upi", "domain", "phone", "telegram", "bank_account", "crypto_wallet") and \
                            self.weight(t, v, ip_domain_count)[0] >= tiers["min_kind_weight"] and f"{t}:{v}" not in flagged:
                        rotating[t].add(v)
            members = sorted(comp)
            campaigns.append({
                "id": "CMP-" + hashlib.sha1(members[0].encode()).hexdigest()[:6].upper(),
                "members": members, "size": len(members),
                "links": len(cl), "strong_links": sum(1 for l in cl if l["tier"] == "strong"),
                "confidence": round(sum(1 for l in cl if l["tier"] == "strong") / max(1, len(cl)), 2),
                "categories": dict(Counter(by_id[m].category for m in comp).most_common(3)),
                "key_identifiers": [{"type": t, "value": v, "links": n} for (t, v), n in shared_ids.most_common(8)],
                "rotation": {t: sorted(vs) for t, vs in rotating.items() if len(vs) > 1},
                "evidence_kinds": sorted({k for l in cl for k in l["kinds"]}),
                "pending_bridges": [{"a": l["a"], "b": l["b"], "via": [e["value"] for e in l["evidence"] if e["flagged"]][:3]} for l in held][:20],
            })
        campaigns.sort(key=lambda c: -c["size"])
        out = {
            "links": links, "campaigns": campaigns, "flagged_identifiers": list(flagged.values()),
            "assignment": {m: ci for m, ci in member_of.items()},
            "stats": {"complaints": len(items), "links": len(links), "active": len(usable),
                      "held": sum(1 for l in links if l["status"] == "held"),
                      "removed": sum(1 for l in links if l["status"] == "removed"),
                      "campaigns": len(campaigns), "flagged_identifiers": len(flagged)},
        }
        if with_questions:
            from .questions import rank_questions
            out["questions"] = rank_questions(self, evidence, flagged, ov, ids, corpus, {it.id: it.category for it in items})
            out["stats"]["questions"] = len(out["questions"])
        return out

    def gather(self, items: list[Item], ov: Overrides, ip_domain_count: dict | None = None) -> tuple[dict, dict, Corpus]:
        """Collect pairwise evidence and flagged identifiers (independent of confirm/remove/decoy decisions)."""
        tiers, dec, ms = self.cfg["tiers"], self.cfg["decoy"], self.cfg["method_similarity"]
        by_id = {it.id: it for it in items}
        corpus = Corpus({it.id: it.text for it in items})

        # 1. inverted index of identifiers (+ provenance of site-derived attributes)
        index: dict[tuple[str, str], set[str]] = defaultdict(set)
        prov: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        for it in items:
            for ident in it.identifiers:
                etype, val = ident[0], ident[1]
                if (etype in self.cfg["evidence"] or etype == "kit") and val:
                    index[(etype, val)].add(it.id)
                    if len(ident) > 2 and ident[2]:
                        prov[(etype, val)][it.id].add(ident[2])
        kit_values = [v for (t, v) in index if t == "kit"]

        def same_source(key: tuple[str, str], a: str, b: str) -> bool:
            p = prov.get(key)
            return bool(p and p.get(a) and p.get(b) and p[a] & p[b])

        # 2. decoy / shared-identifier flags (narrative grouping per identifier)
        def clearly_different(a: str, b: str) -> bool:
            s = corpus.sim(a, b)
            if s < dec["clearly_different_similarity"]:
                return True
            return by_id[a].category != by_id[b].category and s < dec["different_category_similarity"]

        def stories(members: set[str]) -> list[list[str]]:
            """The different stories told by the complaints that share one identifier; a single group means one story."""
            groups, mixed = _narrative_groups(sorted(members), clearly_different)
            if len(groups) == 1 and len(members) >= dec["mixed_min_complaints"] and mixed >= dec["mixed_share"]:
                by_type: dict[str, list[str]] = defaultdict(list)
                for m in sorted(members):
                    by_type[by_id[m].category].append(m)
                return list(by_type.values()) if len(by_type) > 1 else [[m] for m in sorted(members)]
            return groups

        def describe(etype: str, val: str, groups: list[list[str]]) -> dict:
            key = f"{etype}:{val}"
            return {
                "type": etype, "value": val, "complaints": sum(map(len, groups)),
                "groups": [{"size": len(g), "categories": dict(Counter(by_id[m].category for m in g).most_common(3)),
                            "sample": g[:5]} for g in sorted(groups, key=len, reverse=True)],
                "payment": self.kind(etype) == "payment",
                "holds_links": self.kind(etype) not in dec["exempt_kinds"] and key not in ov.genuine_identifiers,
                "officer_status": "decoy" if key in ov.decoy_identifiers else "shared" if key in ov.shared_identifiers else ("genuine" if key in ov.genuine_identifiers else "pending review"),
            }

        flagged: dict[str, dict] = {}
        for (etype, val), members in index.items():
            if len(members) < dec["min_complaints"] or etype in ("kit",):
                continue
            if self.weight(etype, val, ip_domain_count)[0] < tiers["min_kind_weight"]:
                continue  # already too weak to create a link on its own; flagging would only add noise
            sources = set().union(*prov[(etype, val)].values()) if (etype, val) in prov else set()
            if (etype, val) in prov and len(sources) <= 1:
                continue  # every complaint reached this attribute through the same domain: nothing new to flag
            key = f"{etype}:{val}"
            groups = stories(members)
            if len(groups) >= 2:
                flagged[key] = describe(etype, val, groups)

        # The same test for page fingerprints. They reach a complaint through its websites, so one site alone proves nothing.
        shared_pages: dict[str, list[list[str]]] = {}
        if dec["hold_shared_pages"]:
            for v in kit_values:
                members = index[("kit", v)]
                if len(members) < dec["min_complaints"] or len(set().union(*prov[("kit", v)].values())) < 2:
                    continue
                groups = stories(members)
                if len(groups) >= 2:
                    shared_pages[v] = groups

        def flag_page(etype: str, value: str) -> None:
            """Flag a page match when either of its fingerprints is shared by complaints that tell different stories."""
            pages = [v for v in value.split("~") if v in shared_pages]
            if pages:
                flagged.setdefault(f"{etype}:{value}", describe(etype, value, max((shared_pages[v] for v in pages), key=lambda g: sum(map(len, g)))))

        # 3. pairwise evidence
        evidence: dict[tuple[str, str], list[dict]] = defaultdict(list)

        def add(a: str, b: str, etype: str, value: str, w: float, note: str = "") -> None:
            if a == b or w <= 0:
                return
            key = f"{etype}:{value}"
            evidence[_pair(a, b)].append({
                "type": etype, "kind": self.kind(etype if etype not in ("kit_exact", "kit_near") else etype),
                "value": value, "weight": round(w, 3), "note": note, "flagged": key in flagged,
            })

        for (etype, val), members in index.items():
            if etype == "kit" or len(members) < 2:
                continue
            key = f"{etype}:{val}"
            w, note = self.weight(etype, val, ip_domain_count)
            ms_list = sorted(members)
            if len(ms_list) > 200:  # very large groups: chain instead of full clique (same components)
                pairs = list(zip(ms_list, ms_list[1:]))
            else:
                pairs = [(ms_list[i], ms_list[j]) for i in range(len(ms_list)) for j in range(i + 1, len(ms_list))]
            for a, b in pairs:
                if same_source((etype, val), a, b):
                    continue
                add(a, b, etype, val, w, note)

        # kit fingerprints: exact and near (only across different domains)
        # A site has one fingerprint per captured page. However many of its pages match, two sites count as one piece of
        # evidence: the closest match, so a site captured on more pages does not get a stronger link.
        kit_members = {v: index[("kit", v)] for v in kit_values}
        kv = sorted(kit_members)
        matches: dict[tuple[str, str], list[tuple]] = defaultdict(list)

        def match(a: str, v: str, b: str, u: str, similarity: float) -> None:
            if a == b:
                return
            if b < a:
                a, v, b, u = b, u, a, v
            from_a, from_b = prov[("kit", v)][a] or {f"?{a}"}, prov[("kit", u)][b] or {f"?{b}"}
            if not from_a & from_b:                               # two pages of one website say nothing about a second one
                matches[(a, b)].append((-similarity, *sorted((v, u)), {(x, y) for x in from_a for y in from_b}))

        for i, v in enumerate(kv):
            ms_ = sorted(kit_members[v])
            for x in range(len(ms_)):
                for y in range(x + 1, len(ms_)):
                    match(ms_[x], v, ms_[y], v, 1.0)
            for u in kv[i + 1:]:
                s = _kit_similarity(v, u)
                if s >= ms["kit_near_threshold"]:
                    for a in kit_members[v]:
                        for b in kit_members[u]:
                            match(a, v, b, u, s)
        for (a, b), found in matches.items():
            counted: set[tuple[str, str]] = set()
            for closeness, v, u, sites in sorted(found, key=lambda m: m[:3]):
                if counted & sites:
                    continue
                counted |= sites
                flag_page(*(("kit_exact", v) if v == u else ("kit_near", f"{v}~{u}")))
                if v == u:
                    add(a, b, "kit_exact", v, self.cfg["evidence"]["kit_exact"]["weight"], "identical page-structure fingerprint on different domains")
                else:
                    add(a, b, "kit_near", f"{v}~{u}", self.cfg["evidence"]["kit_near"]["weight"], f"fingerprint similarity {-closeness:.2f}")

        # look-alike sibling domains (rotation of a domain inside one operation)
        domains = [v for (t, v) in index if t == "domain"]
        for d1, d2, method in siblings(domains):
            for a in index[("domain", d1)]:
                for b in index[("domain", d2)]:
                    add(a, b, "lookalike_sibling", f"{d1} ~ {d2}", self.cfg["evidence"]["lookalike_sibling"]["weight"], method)

        # identifier-masked narrative similarity
        wmax, smin = self.cfg["evidence"]["method"]["weight"], ms["min_similarity"]
        for a, b in corpus.candidate_pairs():
            s = corpus.sim(a, b)
            if s >= smin:
                w = 0.25 + (wmax - 0.25) * min(1.0, (s - smin) / max(1e-6, 1 - smin))
                add(a, b, "method", f"similarity {s:.2f}", w, "narrative script matches after masking identifiers")

        return evidence, flagged, corpus

    def decide(self, evidence: dict[tuple[str, str], list[dict]], flagged: dict[str, dict], ov: Overrides,
               ids: list[str], sim: Callable[[str, str], float]) -> dict:
        """Decide every link from its evidence and the officer overrides, and return the resulting groups.

        Question previews call this with a hypothetical override, so a preview cannot disagree with the
        recalculation that follows the real answer.

        Held for review unless something else supports them:
          * links resting only on a flagged shared/decoy identifier
          * links resting only on similar wording (common phrases make unrelated victims sound alike)
        """
        dec, ms, tiers = self.cfg["decoy"], self.cfg["method_similarity"], self.cfg["tiers"]

        def holding(e: dict) -> bool:
            key = f'{e["type"]}:{e["value"]}'
            if key in ov.shared_identifiers:
                return True
            return key in flagged and self.kind(e["type"]) not in dec["exempt_kinds"] and key not in ov.genuine_identifiers

        links = []
        known = set(ids)
        # an officer-confirmed pair always joins, even when the system found no evidence of its own
        extra = {p: [] for p in ov.confirmed_pairs if p not in evidence and known.issuperset(p)}
        for (a, b), evs in (evidence | extra).items():
            if ov.decoy_identifiers:
                evs = [e for e in evs if f'{e["type"]}:{e["value"]}' not in ov.decoy_identifiers]
            if not evs and (a, b) not in ov.confirmed_pairs:
                continue
            score = _noisy_or(e["weight"] for e in evs)
            tier = self._tier(evs, score)
            flag_only = script_only = False
            if tier != "weak":
                free = [e for e in evs if not holding(e)]
                flag_only = len(free) < len(evs) and self._tier(free, _noisy_or(e["weight"] for e in free)) == "weak"
                script_only = {e["kind"] for e in evs if e["weight"] >= tiers["min_kind_weight"]} == {"method"}
            pair = (a, b)
            link = {"a": a, "b": b, "evs": evs, "score": score, "tier": tier, "status": "active", "reason": "",
                    "rests_on": "flag" if flag_only else "script" if script_only else ""}
            if pair in ov.removed_pairs:
                link["status"], link["reason"] = "removed", "removed by officer"
            elif pair in ov.confirmed_pairs:
                link["reason"], link["rests_on"], link["confirmed"] = "confirmed by officer", "", True
            links.append(link)

        live = [l for l in links if l["status"] == "active" and (l["tier"] != "weak" or l.get("confirmed"))]
        base = _components(ids, [(l["a"], l["b"]) for l in live if not l["rests_on"]])
        comp_of = {m: ci for ci, comp in enumerate(base) for m in comp}
        # a lone complaint may join ONE established campaign when several of its members tell the same story
        matches: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
        for l in live:
            if l["rests_on"] == "script":
                for one, other in ((l["a"], l["b"]), (l["b"], l["a"])):
                    if len(base[comp_of[one]]) == 1 and len(base[comp_of[other]]) >= ms["attach_min_campaign"]:
                        matches[one][comp_of[other]].add(other)
        attach = {one: next(iter(t)) for one, t in matches.items()
                  if len(t) == 1 and len(next(iter(t.values()))) >= ms["attach_min_matches"]}
        for l in live:
            a, b = l["a"], l["b"]
            if not l["rests_on"]:
                continue
            same = comp_of[a] == comp_of[b]
            if l["rests_on"] == "flag":
                if same:
                    l["reason"] = "flagged identifier, corroborated by other links in the same campaign"
                elif sim(a, b) >= dec["corroborating_similarity"]:
                    l["reason"] = "flagged identifier, corroborated by matching narrative script"
                elif all(not holding(e) or f'{e["type"]}:{e["value"]}' in ov.shared_identifiers for e in l["evs"]):
                    l["status"] = "removed"
                    l["reason"] = "rests only on a contact or website an officer marked as shared"
                else:
                    l["status"] = "held"
                    l["reason"] = "rests only on a flagged shared/decoy identifier with no corroborating evidence; officer review needed"
            elif same:
                l["reason"] = "similar wording, already joined by other evidence"
            elif attach.get(a) == comp_of[b] or attach.get(b) == comp_of[a]:
                l["reason"] = "similar wording to several complaints of one established campaign"
            else:
                l["status"] = "held"
                l["reason"] = "rests only on similar wording; officer review needed"
        comps = _components(ids, [(l["a"], l["b"]) for l in live if l["status"] == "active"])
        return {"links": links, "components": comps}

    def _tier(self, evs: list[dict], score: float) -> str:
        t = self.cfg["tiers"]
        if not evs:
            return "weak"
        kinds = {e["kind"] for e in evs if e["weight"] >= t["min_kind_weight"]}
        if score >= t["strong_score"] and len(kinds) >= 2:
            return "strong"
        if max(e["weight"] for e in evs) >= t["strong_identifier_weight"] or score >= t["suspected_score"]:
            return "suspected"
        return "weak"


# ---------------------------------------------------------------------- helpers
def _noisy_or(ws) -> float:
    p = 1.0
    for w in ws:
        p *= 1 - min(max(w, 0.0), 0.999)
    return 1 - p


def _narrative_groups(members: list[str], clearly_different: Callable[[str, str], bool]) -> tuple[list[list[str]], float]:
    """(groups connected by pairs that are not clearly different, share of all pairs that are clearly different)"""
    different = 0
    parent = {m: m for m in members}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(members)):
        for j in range(i + 1, len(members)):
            if clearly_different(members[i], members[j]):
                different += 1
            else:
                parent[find(members[i])] = find(members[j])
    groups = defaultdict(list)
    for m in members:
        groups[find(m)].append(m)
    return list(groups.values()), different / max(1, len(members) * (len(members) - 1) // 2)


def _components(nodes: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    parent = {n: n for n in nodes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        if a in parent and b in parent:
            parent[find(a)] = find(b)
    groups = defaultdict(list)
    for n in nodes:
        groups[find(n)].append(n)
    return list(groups.values())


def _explain(evs: list[dict], tier: str, score: float) -> str:
    parts = []
    for e in sorted(evs, key=lambda e: -e["weight"])[:4]:
        label = HUMAN.get(e["type"], e["type"])
        extra = f", {e['note']}" if e.get("note") else ""
        flag = " ⚑ flagged shared/decoy" if e["flagged"] else ""
        parts.append(f"{label} {e['value']} ({e['kind']} {e['weight']:.2f}{extra}){flag}")
    return f"{tier.upper()} {score:.2f}: " + " + ".join(parts)


# ------------------------------------------------------------------ baselines
def _cc(items: list[Item], allowed) -> dict[str, int]:
    index = defaultdict(set)
    for it in items:
        for ident in it.identifiers:
            if allowed(ident[0]):
                index[(ident[0], ident[1])].add(it.id)
    edges = [(sorted(ms)[0], m) for ms in index.values() if len(ms) > 1 for m in ms]
    return {m: ci for ci, comp in enumerate(_components([i.id for i in items], edges)) for m in comp}


INFRA_TYPES = {"domain", "url", "ip", "nameserver_set", "cert_fingerprint"}


def baseline_connected_components(items: list[Item]) -> dict[str, int]:
    """Any shared value of any type (including hosting attributes) joins two complaints."""
    return _cc(items, lambda t: True)


def baseline_identifier_components(items: list[Item]) -> dict[str, int]:
    """Connected components over complaint identifiers only (no hosting/kit attributes)."""
    return _cc(items, lambda t: t not in {"ip", "nameserver_set", "cert_fingerprint", "kit"})


def baseline_infrastructure_only(items: list[Item]) -> dict[str, int]:
    """Only web infrastructure (domain, URL, IP, nameservers, certificate) joins complaints."""
    return _cc(items, lambda t: t in INFRA_TYPES)
