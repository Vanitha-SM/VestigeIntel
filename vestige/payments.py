"""Payment mode detection, the 16 payment red flags and the Payment Risk Score (requirements g, h).

Passive only: everything comes from publicly visible page content, decoded QR images and our own
capture history. Heuristics are labelled as such in their reasons so officers can weigh them.
"""
from __future__ import annotations

import re

from . import config, register, rules
from .extract import registrable

MODES = {
    "UPI": r"\bupi\b|gpay|google pay|phonepe|paytm upi|bhim|@ybl|@okaxis|@oksbi|@paytm|@ibl|@axl",
    "Bank Transfer": r"bank transfer|account (no|number)|a/c no|ifsc|beneficiary name",
    "IMPS/NEFT/RTGS": r"\bimps\b|\bneft\b|\brtgs\b",
    "Card": r"debit card|credit card|card number|\bcvv\b|\bvisa\b|\bmaster ?card\b|\brupay\b",
    "Net Banking": r"net ?banking|internet banking",
    "Wallet": r"paytm wallet|mobikwik|amazon pay balance|freecharge|airtel money|jio ?money|wallet balance",
    "Crypto": r"usdt|bitcoin|\bbtc\b|ethereum|\beth\b|trc20|erc20|crypto ?wallet|binance",
    "Gift Card": r"gift ?card|voucher code|google play card|redeem code",
    "Payment Link": r"payment link|pay via link|rzp\.io|razorpay\.me|paytm\.me|imjo\.in",
    "International": r"paypal|western union|moneygram|wise transfer|swift code|skrill|payoneer",
    "Cash Deposit": r"cash deposit|cardless cash|deposit cash",
}
CONSUMER_PSP = {"ybl", "ibl", "axl", "okaxis", "okhdfcbank", "okicici", "oksbi", "paytm", "apl", "yapl", "ptyes", "ptaxis", "pthdfc", "ptsbi"}


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]{4,}", (s or "").lower()) if t not in {"official", "india", "online", "website", "login", "page", "home", "welcome", "secure", "update", "portal"}}


def analyse(analysis: dict | None, domain: str, qr: list[dict], followups: list[dict], history_ids: list[set[str]],
            claimed_entity: str | None) -> dict:
    """Return payment facts (payment.*) plus the display table."""
    if not analysis:
        return {"facts": {"payment.evaluated": None}, "table": {"Payment Mode": "Not assessed (page not captured)"}}
    gw = {d.lower(): n for d, n in (config.known().get("payment_gateways") or {}).items()}
    pages = [analysis] + [f for f in followups if f]
    text = " ".join(p.get("text", "") for p in pages).lower()
    contacts: dict[str, set[str]] = {}
    for p in pages:
        for k, vals in (p.get("contacts") or {}).items():
            contacts.setdefault(k, set()).update(vals)
    qr_ok = [q for q in qr if not q.get("error")]
    qr_upis = {q["upi"] for q in qr_ok if q.get("upi")}
    upis = set(contacts.get("upi", set())) | qr_upis
    accounts = set(contacts.get("bank_account", set()))
    wallets = set(contacts.get("crypto_wallet", set()))
    all_urls = [u for p in pages for u in p.get("scripts", []) + p.get("links", []) + [f["action"] for f in p.get("forms", [])]]
    gateways = sorted({gw[registrable(re.sub(r"^[a-z]+://", "", u).split("/")[0])] for u in all_urls
                       if registrable(re.sub(r"^[a-z]+://", "", u).split("/")[0]) in gw})
    gateway_domains = sorted({registrable(re.sub(r"^[a-z]+://", "", u).split("/")[0]) for u in all_urls
                              if registrable(re.sub(r"^[a-z]+://", "", u).split("/")[0]) in gw})

    modes = [m for m, pat in MODES.items() if re.search(pat, text)]
    if upis and "UPI" not in modes:
        modes.append("UPI")
    if (analysis.get("qr_images") or qr_ok) and "UPI QR" not in modes:
        modes.append("UPI QR")
    if wallets and "Crypto" not in modes:
        modes.append("Crypto")
    if accounts and "Bank Transfer" not in modes:
        modes.append("Bank Transfer")
    if gateways:
        modes.append("Gateway")
    card_fields = any(f in ("card number", "CVV", "card expiry") for p in pages for f in p.get("sensitive_fields", []))
    payment_page = any(p.get("payment_page") for p in pages)

    claim = claimed_entity or analysis.get("title") or ""
    claim_tokens = _tokens(claim) | _tokens(domain.split(".")[0].replace("-", " "))
    facts: dict = {"payment.evaluated": True, "payment.has_upi": True if upis else None, "payment.has_qr": True if (analysis.get("qr_images") or qr) else None}

    anon = []
    if "Crypto" in modes:
        anon.append("cryptocurrency")
    if "Gift Card" in modes:
        anon.append("gift cards/vouchers")
    if "Cash Deposit" in modes:
        anon.append("cash deposit")
    facts["payment.anonymous"] = ("Difficult-to-trace channel offered: " + ", ".join(anon)) if anon else None

    personal = [u for u in upis if u.split("@")[-1] in CONSUMER_PSP or re.fullmatch(r"[6-9]\d{9}", u.split("@")[0])]
    business_claim = bool(analysis.get("posing_as") or re.search(r"pvt|ltd|limited|company|store|shop|services|official", claim.lower()))
    facts["payment.personal_account"] = (f"Consumer UPI handle(s) {', '.join(sorted(personal))} used by a site presenting as a business/authority (heuristic: consumer PSP handle)."
                                         if personal and business_claim else
                                         ("Payment directed to an individual bank account shown on the page." if accounts and business_claim and not gateways else None))
    payees = {q.get("payee_name", "") for q in qr_ok if q.get("payee_name")}
    unrelated = [p for p in payees if claim_tokens and not (_tokens(p) & claim_tokens)]
    facts["payment.unrelated_beneficiary"] = f"QR payee name(s) {', '.join(unrelated)} unrelated to '{claim[:60]}'." if unrelated else None
    mismatch = [u for u in upis if claim_tokens and not any(t[:5] in u for t in claim_tokens)]
    facts["payment.upi_brand_mismatch"] = f"UPI ID(s) {', '.join(sorted(mismatch))} do not reflect the claimed entity '{claim[:60]}'." if mismatch and business_claim else None
    ids = upis | accounts | wallets
    facts["payment.multiple_ids"] = f"{len(ids)} different payment identifiers on one site: {', '.join(sorted(ids)[:6])}." if len(ids) >= 2 else None

    site = registrable(domain)
    pay_links = {registrable(re.sub(r"^[a-z]+://", "", u).split("/")[0]) for u in contacts.get("payment_link", set()) if "://" in u and not u.startswith("upi://")}
    pay_links |= {registrable(re.sub(r"^[a-z]+://", "", u).split("/")[0]) for p in pages for u in p.get("links", []) if re.search(r"/(pay|payment|checkout)\b", u, re.I)}
    bad_links = sorted(d for d in pay_links if d and d != site and d not in gw)
    facts["payment.link_suspicious_domain"] = f"Payment link(s) lead to unrecognised domain(s): {', '.join(bad_links)}." if bad_links else None
    facts["payment.unidentified_gateway"] = ("Payment page collects payment but no recognised payment gateway was identified." if payment_page and not gateways and (card_fields or upis or accounts) else None)
    off_forms = sorted({registrable(re.sub(r"^[a-z]+://", "", f["action"]).split("/")[0]) for p in pages for f in p.get("forms", []) if f.get("action")} - {site, ""} - set(gw))
    off_pages = sorted({registrable(re.sub(r"^[a-z]+://", "", f.get("_url", "")).split("/")[0]) for f in followups if f and f.get("payment_page")} - {site, ""} - set(gw))
    facts["payment.unauthorised_gateway"] = ("Requires verification: card details are collected directly on the site instead of through a recognised gateway." if card_fields and not gateways else
                                             f"Requires verification: the payment form sends to {', '.join(off_forms)}, which is not a known payment gateway." if off_forms and payment_page else None)
    listed = [d for d in sorted({*off_forms, *off_pages, *bad_links}) if register.blacklist_status(d)["status"] == "Confirmed Blacklisted"]
    if listed:
        facts["payment.unauthorised_gateway"] = f"Payment goes through {', '.join(listed)}, which is on an authorised blacklist."
    facts["payment.gateway_domain_mismatch"] = (f"Payment form posts to {', '.join(off_forms)} which differs from the site domain." if off_forms and payment_page else None)
    facts["payment.offsite_payment_page"] = f"Payment page hosted on a different domain: {', '.join(off_pages)}." if off_pages else None
    facts["payment.crypto_only"] = "Only cryptocurrency payment is offered." if "Crypto" in modes and not set(modes) - {"Crypto", "Gift Card"} else None
    facts["payment.gift_card"] = "Payment requested through gift cards/vouchers." if "Gift Card" in modes else None
    qr_count = len(analysis.get("qr_images") or [])
    if qr_count or qr:
        if not qr_ok:
            facts["payment.qr_unidentified"] = "QR code shown but beneficiary could not be identified (not decodable or decoder unavailable)."
        elif not payees:
            facts["payment.qr_unidentified"] = "QR code decoded but carries no payee name."
        else:
            facts["payment.qr_unidentified"] = None
    else:
        facts["payment.qr_unidentified"] = None
    facts["payment.qr_or_link_summary"] = facts.get("payment.qr_unidentified") or facts.get("payment.link_suspicious_domain")
    risky_modes = set(modes) & {"UPI", "UPI QR", "Crypto", "Gift Card", "Bank Transfer", "Cash Deposit"}
    facts["payment.method_business_mismatch"] = (f"Claims to be '{analysis['posing_as']}' but asks for payment by {', '.join(sorted(risky_modes))}."
                                                 if analysis.get("posing_as") and risky_modes else None)
    if len(history_ids) >= 2:
        facts["payment.change_checked"] = True
        changes = sum(1 for a, b in zip(history_ids, history_ids[1:]) if a and b and a != b)
        facts["payment.identifier_changes"] = f"Payment identifiers changed {changes} time(s) across captures." if changes else None
    else:
        facts["payment.change_checked"] = None
        facts["payment.identifier_changes"] = None
    facts["payment.details_in_image_or_text"] = ("Payment details are shown as text/images (" + ", ".join(sorted(ids)[:3] or ["image"]) + ") rather than through a payment interface."
                                                 if (ids or analysis.get("payment_images")) and not gateways else None)

    beneficiary_visible = bool(payees) or bool(re.search(r"beneficiary|account (holder )?name", text))
    suspicious = any(facts.get(k) for k in ("payment.personal_account", "payment.unrelated_beneficiary", "payment.link_suspicious_domain",
                                             "payment.unidentified_gateway", "payment.crypto_only", "payment.gift_card", "payment.method_business_mismatch"))
    table = {
        "Payment Mode": ", ".join(modes) or "None identified",
        "Payment Gateway": "Identified" if gateways else "Not Identified",
        "Gateway Domain": ", ".join(gateway_domains) or "—",
        "Beneficiary Information": "Visible" if beneficiary_visible else "Not Visible",
        "Anonymous Payment Indicator": "Yes" if facts["payment.anonymous"] else "No",
        "Suspicious Payment Indicator": "Yes" if suspicious else "No",
        "Illegal/Unauthorised Gateway Indicator": "Yes" if listed else "Requires Verification" if facts["payment.unauthorised_gateway"] or facts["payment.unidentified_gateway"] else "No",
        "Payment identifiers": sorted(ids),
        "QR payees": [{"upi": q.get("upi"), "name": q.get("payee_name")} for q in qr_ok],
    }
    return {"facts": facts, "table": table, "modes": modes, "identifiers": sorted(ids), "gateways": gateways}


def verification(score: dict, decisions: dict[str, str], site_decision: str | None = None) -> str:
    """Human verification of the payment findings (requirement h): Pending, Confirmed or Rejected."""
    if site_decision in ("reject", "benign"):
        return "Rejected"
    ids = [f["id"] for f in score.get("flags", []) + score.get("dismissed", [])]
    if not ids or any(i not in decisions for i in ids):
        return "Pending"
    return "Confirmed" if any(decisions[i] == "confirm" for i in ids) else "Rejected"


def score(facts: dict, dismissed: set[str] | None = None) -> dict:
    cfg = config.load("payment_flags")
    res = rules.run_rules(cfg["flags"], facts)
    applicable = res["fired"] + res["passed"]             # a dismissed flag still counts as checked, not as risk
    dismissed_flags = [r for r in res["fired"] if r["id"] in (dismissed or set())]
    res["fired"] = [r for r in res["fired"] if r not in dismissed_flags]
    total = sum(r["weight"] for r in applicable)
    fired = sum(r["weight"] for r in res["fired"])
    pct = round(min(100.0, 100 * fired / cfg["full"]), 1) if total else None
    return {"flags": res["fired"], "dismissed": dismissed_flags, "count": len(res["fired"]), "applicable": len(applicable),
            "not_assessed": res["unassessed"], "percent": pct, "level": rules.level_for(pct, cfg["levels"]) if total else "Not assessed"}
