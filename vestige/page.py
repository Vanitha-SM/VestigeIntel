"""Passive page analysis: forms, sensitive fields, login/payment cues, contacts, claims, assets."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .extract import Extractor, registrable

SENSITIVE = {
    "password": r"pass(word|wd)?|pwd|mpin|\bpin\b",
    "OTP": r"\botp\b|one.?time",
    "card number": r"card.?(no|num)|cardnumber|\bccnum\b|debit.?card|credit.?card",
    "CVV": r"\bcvv\b|\bcvc\b|security.?code",
    "card expiry": r"expiry|exp.?date|valid.?thru",
    "Aadhaar": r"aadhaa?r|uidai",
    "PAN": r"\bpan\b|pan.?(no|number|card)",
    "bank account": r"account.?(no|number)|acc.?no|ifsc",
    "net-banking user ID": r"user.?id|customer.?id|login.?id",
    "date of birth": r"\bdob\b|date.?of.?birth",
}
CLAIMS = {
    "unrealistic": r"(guaranteed|assured|fixed)\s+(profit|returns?|income)|\d{1,3}\s?%\s*(daily|per day|weekly|monthly)\s*(profit|returns?)?|double your money|earn\s+(rs\.?|₹|inr)?\s?\d[\d,]*\s*(per|a)\s*day|risk.?free",
    "urgent": r"within\s+\d+\s*(minutes|hours|mins|hrs)|immediately|last chance|account will be (blocked|suspended|closed)|pay now to avoid|today only|limited (time|slots)|\burgent(ly)?\b",
    "misleading": r"government approved|rbi approved|sebi registered|100% (safe|genuine|legal)|official (partner|website)|certified by|ministry of|refund (will be|is) (processed|credited)",
}
GOV = r"government of india|police department|cyber ?crime|ministry|income tax department|uidai|customs department|tamil nadu police|\bcbi\b|enforcement directorate"
BANKS = r"state bank of india|\bsbi\b|hdfc bank|icici bank|axis bank|kotak|canara bank|indian bank|punjab national|bank of baroda|net ?banking"
# A page that takes net banking, or runs a bank's card offer, is not claiming to be the bank. It poses as one if the name is in the title,
# a heading, the logo or a welcome line, or if the page also asks for something only the bank or office should ask for.
INSTITUTION = f"{GOV}|{BANKS}".replace("|net ?banking", "")
SECRETS = {"OTP", "card number", "CVV", "card expiry", "Aadhaar", "PAN"}
LOGIN = r"\blog ?in\b|sign ?in|verify your account|re-?activate|kyc update"
PAYMENT = r"pay now|make payment|scan (and|&|to) pay|upi id|payment details|deposit|recharge|add funds|checkout|bank transfer|\bneft\b|\bimps\b|\brtgs\b|(processing|registration|claim|advance) fee"


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_parts: list[str] = []
        self.title = ""
        self.headings: list[str] = []
        self._in_heading = False
        self._in_title = False
        self._skip = 0
        self.forms: list[dict] = []
        self.inputs_outside: list[dict] = []
        self.links: list[str] = []
        self.images: list[dict] = []
        self.scripts: list[str] = []
        self.inline_scripts: list[str] = []
        self._in_script = False
        self.styles: list[str] = []
        self.iframes: list[str] = []
        self.meta_refresh = ""
        self.favicon = ""
        self.structure: list[str] = []
        self.classes: list[str] = []
        self._stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        self._stack.append(tag)
        self.structure.append("/".join(self._stack[-3:]) + "[" + ",".join(sorted(k for k in a if k not in ("href", "src", "content", "value", "alt", "title"))) + "]")
        if a.get("class"):
            self.classes.extend(a["class"].split())
        if tag in ("script", "style", "noscript"):
            self._skip += 1
            if tag == "script":
                if a.get("src"):
                    self.scripts.append(a["src"])
                else:
                    self._in_script = True
        if tag in ("h1", "h2"):
            self._in_heading = True
        if tag == "title":
            self._in_title = True
        elif tag == "form":
            self.forms.append({"action": a.get("action", ""), "method": a.get("method", "get").lower(), "fields": []})
        elif tag in ("input", "select", "textarea"):
            f = {"tag": tag, "type": a.get("type", "text").lower(), "name": a.get("name", ""), "id": a.get("id", ""),
                 "placeholder": a.get("placeholder", ""), "autocomplete": a.get("autocomplete", "")}
            (self.forms[-1]["fields"] if self.forms and "form" in self._stack else self.inputs_outside).append(f)
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "img":
            self.images.append({"src": a.get("src", ""), "alt": a.get("alt", ""), "cls": a.get("class", "")})
        elif tag == "iframe" and a.get("src"):
            self.iframes.append(a["src"])
        elif tag == "link":
            rel = a.get("rel", "").lower()
            if "icon" in rel:
                self.favicon = a.get("href", "")
            if "stylesheet" in rel and a.get("href"):
                self.styles.append(a["href"])
        elif tag == "meta" and a.get("http-equiv", "").lower() == "refresh":
            self.meta_refresh = a.get("content", "")
        if tag in ("input", "img", "br", "hr", "meta", "link"):
            self._stack.pop()

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1)
            self._in_script = False
        if tag in ("h1", "h2"):
            self._in_heading = False
        if tag == "title":
            self._in_title = False
        if tag in self._stack:
            while self._stack and self._stack.pop() != tag:
                pass

    def handle_data(self, data):
        if self._in_title:
            self.title += data.strip()
        if self._in_script:
            self.inline_scripts.append(data)
        elif not self._skip and data.strip():
            self.text_parts.append(data.strip())
            if self._in_heading:
                self.headings.append(data.strip())


def parse(html: str) -> _Parser:
    p = _Parser()
    try:
        p.feed(html or "")
        p.close()
    except Exception:  # noqa: BLE001 - malformed HTML must not stop capture
        pass
    return p


def _match(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text, re.I)
    return m.group(0) if m else None


def _sensitive(fields: list[dict]) -> list[str]:
    return sorted({label for f in fields for label, pat in SENSITIVE.items()
                   if re.search(pat, " ".join([f["name"], f["id"], f["placeholder"], f["autocomplete"], f["type"]]), re.I)
                   or (label == "password" and f["type"] == "password")})


def asks_for_secrets(p: _Parser) -> bool:
    """Does the page itself have a box for a password, OTP, card or identity number?"""
    return bool((SECRETS | {"password"}) & set(_sensitive([f for form in p.forms for f in form["fields"]] + p.inputs_outside)))


def analyze(html: str, url: str) -> dict:
    p = parse(html)
    text = re.sub(r"\s+", " ", " ".join(p.text_parts))
    low = text.lower()
    host = registrable(urlsplit(url).hostname or "")
    fields = [f for form in p.forms for f in form["fields"]] + p.inputs_outside
    sensitive = _sensitive(fields)
    abs_links = [urljoin(url, h) for h in p.links if not h.startswith(("javascript:", "#", "mailto:", "tel:"))]
    ext_domains = sorted({registrable(urlsplit(h).hostname or "") for h in abs_links if urlsplit(h).hostname} - {host})
    inds = Extractor().extract(text + " " + " ".join(p.links), source="page")
    contacts = {t: sorted({i.normalized for i in inds if i.type == t}) for t in ("phone", "whatsapp", "email", "telegram", "upi", "crypto_wallet", "bank_account", "payment_link", "instagram", "facebook")}
    js = " ".join(p.inline_scripts)
    claimed = " . ".join([p.title, *p.headings, *(i["alt"] for i in p.images if "logo" in (i["src"] + i["alt"] + i["cls"]).lower()),
                          *re.findall(r"welcome to [^.!?]{0,60}", low)])
    js_redirect = _match(r"(window\.)?location(\.href)?\s*=\s*['\"][^'\"]+|location\.replace\([^)]*\)", js)
    qr_images = [urljoin(url, i["src"]) for i in p.images if re.search(r"qr|scan|upi|pay", i["src"] + i["alt"] + i["cls"], re.I)]
    payment_imgs = [urljoin(url, i["src"]) for i in p.images if re.search(r"bank|account|upi|payment|details", i["src"] + i["alt"], re.I)]
    return {
        "title": p.title[:300],
        "text": text[:20000],
        "forms": [{"action": urljoin(url, f["action"]) if f["action"] else url, "method": f["method"],
                   "fields": [x["name"] or x["id"] or x["type"] for x in f["fields"]]} for f in p.forms],
        "has_password": any(f["type"] == "password" for f in fields),
        "sensitive_fields": sensitive,
        "registration_form": bool(re.search(r"register|sign ?up|create account|apply now", low)) and len(fields) >= 3,
        "login_page": bool(_match(LOGIN, low)) and any(f["type"] == "password" or re.search(SENSITIVE["OTP"], f["name"] + f["placeholder"], re.I) for f in fields),
        "payment_page": bool(_match(PAYMENT, low)) or bool(contacts["upi"]) or bool(qr_images),
        "contacts": contacts,
        "claims": {k: _match(v, low) for k, v in CLAIMS.items()},
        "gov_identity": _match(GOV, low + " " + p.title.lower()),
        "bank_identity": _match(BANKS, low + " " + p.title.lower()),
        "posing_as": _match(INSTITUTION, claimed) or (_match(INSTITUTION, text) if SECRETS & set(sensitive) else None),
        "external_domains": ext_domains[:50],
        "links": abs_links[:300],
        "scripts": [urljoin(url, s) for s in p.scripts][:100],
        "styles": [urljoin(url, s) for s in p.styles][:50],
        "iframes": [urljoin(url, s) for s in p.iframes][:20],
        "qr_images": qr_images[:10],
        "payment_images": payment_imgs[:10],
        "meta_refresh": p.meta_refresh,
        "js_redirect": js_redirect,
        "favicon": urljoin(url, p.favicon) if p.favicon else "",
        "_structure": p.structure,
        "_classes": p.classes,
        "_fields": [x["name"] or x["type"] for x in fields],
    }
