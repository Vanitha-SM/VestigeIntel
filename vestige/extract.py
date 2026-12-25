"""Indicator extraction: patterns + context NLP (+ optional local LLM, grounded to the source).

Every indicator keeps its source span, so an officer can see exactly where it came from, and a
role (suspect / complainant / unknown) so the complainant's own details never link complaints.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from urllib.parse import urlsplit, parse_qs

from . import config
from .normalize import normalise, span_to_source, canonical

TLDS = ("com|in|net|org|co|xyz|top|site|online|shop|store|info|live|app|vip|club|click|io|me|biz|cc|ly|"
        "pro|win|bet|cash|money|finance|tech|space|website|fun|icu|buzz|link|today|world|life|trade|"
        "loan|work|jobs|ltd|asia|us|uk|ru|cn|tk|ml|ga|cf|gq|pw|su|ws|to|gg|ai|dev|cloud|group|digital|"
        "services|support|help|news|email|biz|mobi|tv|best|rest|sbs|cfd|bond|homes|lat|quest")
SECOND_LEVEL = {"co.in", "gov.in", "org.in", "net.in", "ac.in", "nic.in", "res.in", "firm.in", "gen.in",
                "ind.in", "co.uk", "org.uk", "com.au", "co.za", "com.br", "com.sg"}

RE_URL = re.compile(r"\b(?:(?:https?|upi)://|www\.)[^\s<>\"'(){}\[\]]+", re.I)
RE_DOMAIN = re.compile(r"\b((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:" + TLDS + r"))\b(?![@\w-])", re.I)
RE_EMAIL = re.compile(r"\b[a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}\b", re.I)
RE_UPI = re.compile(r"\b[a-z0-9][a-z0-9._-]{1,255}@[a-z][a-z0-9]{1,63}\b(?!\.[a-z])", re.I)
# written as one block, 5-5, 3-3-4, 4-3-3, or ten separately spaced digits
RE_PHONE = re.compile(r"(?<![\d+])(?<!\d[\s-])(?:\+?91[\s-]?|0)?(?:[6-9]\d{4}[\s-]?\d{5}|[6-9]\d{2}[\s-]\d{3}[\s-]\d{4}|"
                      r"[6-9]\d{3}[\s-]\d{3}[\s-]\d{3}|[6-9](?:[\s-]\d){9})(?![\s-]?\d)")
# social links typed without http://
RE_BARE_SOCIAL = re.compile(r"(?<![\w@./-])(?:m\.)?(?:t\.me|telegram\.me|wa\.me|chat\.whatsapp\.com|instagram\.com|facebook\.com|fb\.com|fb\.me|"
                            r"x\.com|twitter\.com|youtube\.com|linkedin\.com)/[\w.+/@?=&-]+", re.I)
RE_TOLLFREE = re.compile(r"(?<!\d)(1800(?:[\s-]?\d){6,7})(?!\d)")
RE_HANDLE = re.compile(r"(?<![\w@.])@([a-z0-9_][a-z0-9_.]{2,31})\b", re.I)
RE_BTC = re.compile(r"\b(bc1[a-z0-9]{25,59}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})\b")
RE_ETH = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
RE_TRON = re.compile(r"\bT[1-9A-HJ-NP-Za-km-z]{33}\b")
RE_ACCOUNT = re.compile(r"(?<!\d)(\d{9,18})(?!\d)")
RE_IFSC = re.compile(r"\b([A-Z]{4}0[A-Z0-9]{6})\b")
RE_APK = re.compile(r"\b([\w-]{2,64}\.apk)\b", re.I)
RE_GIFT = re.compile(r"\b(amazon pay gift card|amazon gift card|google play (?:gift )?card|apple gift card|steam (?:gift )?card|flipkart gift card|gift ?cards?|vouchers?)\b", re.I)

ACCOUNT_CUE = re.compile(r"(a/c|acc(?:oun)?t?|bank account|கணக்கு)\.?\s*(?:no|number|num|எண்)?\.?\s*[:#-]?\s*$", re.I)
COMPLAINANT_CUE = re.compile(
    r"\b(my|mine|our|en(?:noda|nudaya)?|enga|from my|to my|my own|victim'?s?|complainant'?s?|na(?:n)?)\s+"
    r"(?:\w+\s+){0,2}(mobile|number|no|phone|account|a/c|upi|email|mail|id|gpay|phonepe|paytm)\b[^.]{0,6}$|"
    # Tamil script: "my" + number / phone / mobile / account / e-mail
    r"(?<![\u0B80-\u0BFF])(?:என்|என்னுடைய|எனது)\s+(?:[\u0B80-\u0BFF]+\s+)?(?:எண்|தொலைபேசி|மொபைல்|கணக்கு|மின்னஞ்சல்)[^.]{0,6}$", re.I)
# other ways of saying "this one is mine", right before the value
OWN_CUE = re.compile(
    r"\b(?:my|mine is|en|ennoda|ennudaya)\s*$|\bi\s+(?:have\s+)?(?:paid|sent|transferred)\b[^.]{0,25}\bfrom\s*$|"
    r"\b(?:reach|contact|call|ring|inform|update|reply to|enna contact)\s+(?:me|panna)\s*(?:back\s*)?(?:on|at)?\s*$|\bto me (?:on|at)\s*$|"
    r"\b(?:i|naan)\s+(?:am |was |have been )?(?:using|use|hold|own)\b[^.]{0,20}$|\b(?:naan|enakku)\s*$|"
    r"(?<![\u0B80-\u0BFF])(?:என்|என்னுடைய|எனது)\s+(?:(?:UPI|ஐடி|கைபேசி|முகவரி|சிம்)\s+){0,2}$|"
    r"(?<![\u0B80-\u0BFF])நான்\s+(?:பயன்படுத்தும்\s+(?:எண்\s+)?)?$|என்னைத் தொடர்பு\s?கொள்ள\s*$", re.I)
SUSPECT_CUE = re.compile(
    r"(his|her|their|fraud(?:ster)?s?|scammer|suspect|accused|caller|avan|aval|avanga|unknown person|"
    r"sent to|transferred to|paid to|pay to|deposit(?:ed)? (?:in)?to|asked (?:me )?to pay|call(?:ed)? from|"
    r"called me from|contacted me (?:on|via|through)|message(?:d)? from|whatsapp(?:ed)? from|"
    r"number|upi id|account|link|website|site|channel|group|handle|id|whats\s?app|telegram|email|mail)\W{0,12}$", re.I)
CTX = {
    "whatsapp": re.compile(r"whats\s?app|wa\b|watsapp|whatsup|வாட்ஸ்\s?அப்|வாட்ஸப்", re.I),
    "telegram": re.compile(r"telegram|tg\b|tele\b|டெலிகிராம", re.I),
    "instagram": re.compile(r"insta(?:gram)?|\big\b|இன்ஸ்டா", re.I),
    "facebook": re.compile(r"facebook|\bfb\b|பேஸ்புக்|ஃபேஸ்புக்", re.I),
    "upi": re.compile(r"upi|gpay|google pay|phonepe|paytm|bhim|vpa|யுபிஐ", re.I),
    "crypto": re.compile(r"usdt|btc|bitcoin|eth|crypto|wallet|trc20|erc20|binance", re.I),
}


@dataclass
class Indicator:
    type: str
    value: str
    normalized: str
    start: int
    end: int
    context: str
    role: str = "unknown"
    source: str = "narrative"
    method: str = "pattern"
    confidence: float = 0.9
    note: str = ""

    def dict(self) -> dict:
        return asdict(self)


def is_hosted(key: str) -> bool:
    """True for a page on a shared platform ("t.me/handle"), as opposed to a domain."""
    return "/" in (key or "") and "://" not in key


def registrable(host: str) -> str:
    if is_hosted(host):
        return host.lower()
    host = (host or "").lower().strip(".").split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def norm_phone(digits: str) -> str:
    d = re.sub(r"\D", "", digits)
    if d.startswith("1800"):
        return "+91" + d
    if len(d) > 10 and d.startswith("91"):
        d = d[2:]
    if len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return "+91" + d[-10:]


def norm_url(url: str) -> str:
    u = url.strip().rstrip(".,;:!?)]}'\"")
    if u.lower().startswith("www."):
        u = "http://" + u
    try:
        p = urlsplit(u)
    except ValueError:
        return u.lower()
    host = (p.hostname or "").lower()
    path = p.path.rstrip("/")
    q = ("?" + p.query) if p.query else ""
    return f"{p.scheme.lower()}://{host}{path}{q}"


def _context(text: str, s: int, e: int, width: int = 60) -> str:
    return text[max(0, s - width): min(len(text), e + width)].replace("\n", " ")


class Extractor:
    def __init__(self) -> None:
        k = config.known()
        self.upi_handles = set(h.lower() for h in k.get("upi_handles", []))
        self.platforms = set(k.get("platform_domains", []))
        self.gateways = {d.lower(): n for d, n in (k.get("payment_gateways") or {}).items()}
        self.helplines = set(norm_phone(h) if len(re.sub(r"\D", "", h)) >= 10 else h for h in k.get("helplines", []))

    # ------------------------------------------------------------------ public
    def extract(self, text: str, source: str = "narrative", complainant_values: set[str] | None = None) -> list[Indicator]:
        if not text:
            return []
        clean, omap = normalise(text)
        found: list[Indicator] = []
        taken: list[tuple[int, int]] = []

        def add(typ: str, s: int, e: int, normalized: str, conf: float = 0.9, note: str = "", claim: bool = True) -> Indicator:
            ss, se = span_to_source(omap, s, e, len(text))
            ind = Indicator(typ, text[ss:se], normalized, ss, se, _context(text, ss, se), source=source,
                            confidence=conf, note=note)
            found.append(ind)
            if claim:
                taken.append((s, e))
            return ind

        def free(s: int, e: int) -> bool:
            return all(e <= a or s >= b for a, b in taken)

        # URLs first: they own their span
        for m in RE_URL.finditer(clean):
            raw = m.group(0).rstrip(".,;:!?)]}'\"")
            e = m.start() + len(raw)
            self._classify_url(raw, m.start(), e, add)
        for m in RE_BARE_SOCIAL.finditer(clean):
            raw = m.group(0).rstrip("./-")
            if free(m.start(), m.start() + len(raw)):
                self._classify_url("https://" + raw, m.start(), m.start() + len(raw), add)
        for m in RE_EMAIL.finditer(clean):
            if not free(m.start(), m.end()):
                continue
            local, _, dom = m.group(0).lower().partition("@")
            if dom.split(".")[0] in self.upi_handles and dom.count(".") == 0:
                continue
            add("email", m.start(), m.end(), m.group(0).lower())
        for m in RE_UPI.finditer(clean):
            if not free(m.start(), m.end()):
                continue
            handle = m.group(0).split("@", 1)[1].lower()
            ctx = clean[max(0, m.start() - 40):m.end() + 20]
            if handle in self.upi_handles:
                add("upi", m.start(), m.end(), m.group(0).lower(), 0.95)
            elif CTX["upi"].search(ctx):
                add("upi", m.start(), m.end(), m.group(0).lower(), 0.7, "unrecognised PSP handle; UPI context nearby")
        for m in RE_DOMAIN.finditer(clean):
            if not free(m.start(), m.end()):
                continue
            host = m.group(1).lower()
            if re.fullmatch(r"[\d.]+", host) or len(host) < 4:
                continue
            dom = registrable(host)
            if dom in self.platforms:
                continue
            add("domain", m.start(), m.end(), dom, 0.85)
            add("url", m.start(), m.end(), "http://" + host, 0.6, "bare domain; scheme assumed", claim=False)
        for m in RE_TOLLFREE.finditer(clean):
            if free(m.start(), m.end()):
                add("phone", m.start(), m.end(), norm_phone(m.group(1)), 0.85)
        for m in RE_PHONE.finditer(clean):
            if not free(m.start(), m.end()):
                continue
            num = norm_phone(m.group(0))
            ctx = clean[max(0, m.start() - 50):m.start()]
            typ = "whatsapp" if CTX["whatsapp"].search(ctx) else "phone"
            add(typ, m.start(), m.end(), num, 0.9)
        for m in RE_ETH.finditer(clean):
            add("crypto_wallet", m.start(), m.end(), m.group(0).lower(), 0.95, "ETH/EVM address")
        for regex, note in ((RE_TRON, "TRON address"), (RE_BTC, "Bitcoin address")):
            for m in regex.finditer(clean):
                if free(m.start(), m.end()) and (CTX["crypto"].search(clean[max(0, m.start() - 80):m.start()]) or m.group(0).startswith("bc1")):
                    add("crypto_wallet", m.start(), m.end(), m.group(0), 0.85, note)
        for m in RE_ACCOUNT.finditer(clean):
            if free(m.start(), m.end()) and ACCOUNT_CUE.search(clean[max(0, m.start() - 30):m.start()]):
                add("bank_account", m.start(), m.end(), m.group(1), 0.85)
        for m in RE_IFSC.finditer(clean):
            add("ifsc", m.start(), m.end(), m.group(1).upper(), 0.9, claim=False)
        for m in RE_HANDLE.finditer(clean):
            if not free(m.start(), m.end()):
                continue
            ctx = clean[max(0, m.start() - 60):m.end() + 30]
            for typ in ("telegram", "instagram", "facebook"):
                if CTX[typ].search(ctx):
                    add(typ, m.start(), m.end(), m.group(1).lower(), 0.8, "handle with platform context")
                    break
        for m in RE_APK.finditer(clean):
            add("apk", m.start(), m.end(), m.group(1).lower(), 0.8, claim=False)
        for m in RE_GIFT.finditer(clean):
            add("gift_card", m.start(), m.end(), m.group(1).lower(), 0.6, "payment requested by gift card/voucher", claim=False)

        self._assign_roles(text, found, complainant_values or set())
        return _dedupe(found)

    # ----------------------------------------------------------------- helpers
    def _classify_url(self, raw: str, s: int, e: int, add) -> None:
        if raw.lower().startswith("upi://"):
            pa = parse_qs(urlsplit(raw).query).get("pa", [""])[0].lower()
            add("payment_link", s, e, raw, 0.95, "UPI deep link")
            if pa:
                add("upi", s, e, pa, 0.95, "payee address inside upi:// link", claim=False)
            return
        nu = norm_url(raw)
        host = urlsplit(nu).hostname or ""
        dom = registrable(host)
        path = urlsplit(nu).path.strip("/")
        if dom in ("t.me", "telegram.me"):
            # t.me/s/name (web preview) and t.me/name/123 (one message) are the same channel as t.me/name
            name = re.sub(r"^s/", "", path.lower())
            name = re.sub(r"^([a-z]\w{3,})/\d+$", r"\1", name)
            add("telegram", s, e, name or host, 0.95)
        elif dom in ("wa.me",) or (dom == "whatsapp.com" and "phone=" in nu):
            digits = re.sub(r"\D", "", path or parse_qs(urlsplit(nu).query).get("phone", [""])[0])
            add("whatsapp", s, e, norm_phone(digits) if len(digits) >= 10 else nu, 0.95)
        elif dom == "whatsapp.com" and host.startswith("chat."):
            add("whatsapp", s, e, nu, 0.95, "WhatsApp group invite")
        elif dom == "instagram.com":
            first, _, rest = path.partition("/")
            if first in ("p", "reel", "reels", "tv", "explore"):      # names a post, not an account
                add("url", s, e, nu, 0.6, "Instagram post; the account is not named in the link")
            else:
                add("instagram", s, e, (rest.split("/")[0] if first == "stories" and rest else first).lower() or nu, 0.95)
        elif dom in ("facebook.com", "fb.com", "fb.me"):
            number = parse_qs(urlsplit(nu).query).get("id", [""])[0]     # profile.php alone would make every such account equal
            add("facebook", s, e, f"profile.php?id={number}" if path.lower() == "profile.php" and number else path.lower() or nu, 0.95)
        elif dom in self.gateways or re.search(r"/(pay|payment|checkout)\b", path, re.I):
            add("payment_link", s, e, nu, 0.9, self.gateways.get(dom, "payment path"))
            if dom not in self.gateways and dom not in self.platforms:
                add("url", s, e, nu, 0.95, claim=False)
                add("domain", s, e, dom, 0.95, claim=False)
        elif dom in self.platforms:
            add("url", s, e, nu, 0.6, "platform URL (not a suspect domain)")
        else:
            add("url", s, e, nu, 0.95)
            add("domain", s, e, dom, 0.95, claim=False)

    def _assign_roles(self, text: str, found: list[Indicator], complainant_values: set[str]) -> None:
        for ind in found:
            if ind.source.startswith("suspect"):
                ind.role = "suspect"
                continue
            if ind.source.startswith("complainant") or canonical(ind.normalized) in complainant_values:
                ind.role = "complainant"
                continue
            if ind.type == "phone" and ind.normalized in self.helplines:
                ind.role = "reference"
                ind.note = (ind.note + "; known helpline").strip("; ")
                continue
            before = text[max(0, ind.start - 45):ind.start]
            earlier = text[max(0, ind.start - 160):ind.start]
            quoted = earlier.count('"') % 2 == 1 or earlier.rfind("“") > earlier.rfind("”")     # "my number is ..." said by someone else
            if not quoted and (COMPLAINANT_CUE.search(before) or OWN_CUE.search(before)):
                ind.role = "complainant"
            elif SUSPECT_CUE.search(before) or ind.type in ("url", "domain", "telegram", "crypto_wallet", "payment_link", "apk"):
                ind.role = "suspect"


PROFILE_HOSTS = {"telegram": "t.me", "instagram": "instagram.com", "facebook": "facebook.com"}


def page_target(ind: Indicator, known: dict) -> tuple[str, str] | None:
    """(url to open, domain or "platform/page" key) for an indicator that names a page on the web, else None."""
    if ind.type in PROFILE_HOSTS:
        host, name = PROFILE_HOSTS[ind.type], ind.normalized
        if "://" in name or name == host:
            return None
        invite = re.search(r"(?:joinchat/|\+)[\w-]+", ind.value)      # invite codes are case-sensitive
        return f"https://{host}/{invite.group(0) if ind.type == 'telegram' and invite else name}", f"{host}/{name}"
    if ind.type not in ("url", "payment_link") or not ind.normalized.startswith("http"):
        return None
    p = urlsplit(ind.normalized)
    dom = registrable(p.hostname or "")
    if dom in known.get("hosted_pages", []):
        path = p.path.strip("/") + (f"?{p.query}" if p.query else "")
        return (ind.normalized, f"{dom}/{path.lower()}") if path else None
    return None if dom in known.get("platform_domains", []) else (ind.normalized, dom)


def _dedupe(found: list[Indicator]) -> list[Indicator]:
    seen, out = set(), []
    for ind in found:
        key = (ind.type, ind.normalized, ind.start)
        if key not in seen:
            seen.add(key)
            out.append(ind)
    return out


PROPOSAL_SHAPE = {"upi": RE_UPI, "email": RE_EMAIL, "bank_account": RE_ACCOUNT}


def merge_proposals(found: list[Indicator], proposed: list[Indicator]) -> list[Indicator]:
    """The model's values that the rules have not already read, whatever type the rules gave them."""
    have = {i.normalized for i in found}
    return [i for i in proposed if i.normalized not in have]


def _normalise_proposal(typ: str, value: str) -> str | None:
    """Bring a model's value to the same form the rules use, so equal values compare equal. None = not that type."""
    v = canonical(value)
    if typ in ("phone", "whatsapp") and "chat.whatsapp.com" not in v:
        return norm_phone(v) if len(re.sub(r"\D", "", v)) >= 10 else None
    if typ in ("telegram", "instagram", "facebook"):
        return re.sub(r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|instagram\.com|facebook\.com|fb\.com|fb\.me)/", "", v).strip("@/") or None
    if typ == "domain":
        host = urlsplit(v if "://" in v else "http://" + v).hostname or ""
        return registrable(host) if "." in host else None
    if typ in ("url", "payment_link"):
        return norm_url(v if "://" in v else "http://" + v)
    shape = PROPOSAL_SHAPE.get(typ)
    return v if shape is None or shape.fullmatch(v) else None


def ground(llm_items: list[dict], text: str) -> tuple[list[Indicator], list[dict]]:
    """Accept an LLM-proposed value only if it is literally present in the (normalised) source."""
    clean, omap = normalise(text)
    flat = canonical(clean)
    accepted, rejected = [], []
    for it in llm_items:
        val = str(it.get("value", "")).strip()
        typ = str(it.get("type", "")).strip().lower()
        if not val or not typ:
            continue
        val = normalise(val)[0]             # the same de-obfuscation the source text gets
        c = canonical(val)
        idx = clean.lower().find(val.lower())
        if idx < 0 and c not in flat:
            rejected.append({"type": typ, "value": val, "reason": "not found in source text"})
            continue
        try:
            normalized = _normalise_proposal(typ, val)
        except ValueError:                  # not a parseable address
            normalized = None
        edge = idx >= 0 and re.search(r"[\w.@-]$", clean[:idx][-1:] or " ") and re.match(r"[\w@]", clean[idx:idx + 1])
        if normalized and edge:             # "victim@gmail.com" cut out of "me.victim@gmail.com"
            rejected.append({"type": typ, "value": val, "reason": "only part of a longer value in the source text"})
            continue
        if not normalized:
            rejected.append({"type": typ, "value": val, "reason": f"not a valid {typ}"})
            continue
        if idx >= 0:
            s, e = span_to_source(omap, idx, idx + len(val), len(text))
        else:
            s, e = 0, 0
        accepted.append(Indicator(typ, text[s:e] if e else val, normalized, s, e,
                                  _context(text, s, e), role=str(it.get("role", "unknown")), method="llm",
                                  confidence=0.7, note="LLM proposal, verified present in source"))
    return accepted, rejected
