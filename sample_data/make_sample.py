"""Build the synthetic demo dataset: ncrp_sample.xlsx/.csv, intel_seed.json, intel_fixtures.json.

    python sample_data/make_sample.py

Everything here is fictional. IPs use documentation ranges (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24)
except a few Cloudflare-style addresses that demonstrate "common infrastructure counts for little".
"""
from __future__ import annotations

import csv
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from vestige.synth import CATEGORY_PHRASES, DISTRICTS, GENERIC  # noqa: E402

R = random.Random(2026)
TODAY = date.today()
HEADER = ["Acknowledgement No", "Complaint Date", "District", "Category", "Sub Category", "Crime Additional Information",
          "Suspect Name", "Suspect Mobile No", "Suspect Email", "Suspect Bank Account", "Suspect UPI", "Suspect Website/URL",
          "Complainant Name", "Complainant Mobile", "Complainant Email"]
NAMES = ["Arun", "Priya", "Karthik", "Divya", "Senthil", "Meena", "Vijay", "Lakshmi", "Suresh", "Anitha", "Ravi", "Kavitha",
         "Ganesh", "Revathi", "Prakash", "Deepa", "Manoj", "Saranya", "Bala", "Nithya"]
rows: list[dict] = []


def phone() -> str:
    return R.choice("6789") + "".join(R.choice("0123456789") for _ in range(9))


def add(category: str, sub: str, text: str, **suspect) -> None:
    n = len(rows) + 1
    name = R.choice(NAMES) + " " + R.choice("ABCDEFGKMRS") + "."
    mob = phone()
    if R.random() < 0.3:
        text += f" My mobile number is {mob}."
    rows.append({
        "Acknowledgement No": f"3112{TODAY.strftime('%y%m')}{n:05d}", "Complaint Date": (TODAY - timedelta(days=R.randint(0, 2))).isoformat(),
        "District": R.choice(DISTRICTS), "Category": category, "Sub Category": sub, "Crime Additional Information": text,
        "Suspect Name": suspect.get("name", ""), "Suspect Mobile No": suspect.get("mobile", ""), "Suspect Email": suspect.get("email", ""),
        "Suspect Bank Account": suspect.get("account", ""), "Suspect UPI": suspect.get("upi", ""), "Suspect Website/URL": suspect.get("url", ""),
        "Complainant Name": name, "Complainant Mobile": mob, "Complainant Email": f"{name.split()[0].lower()}{n}@example.com",
    })


def story(cat: str, *extra: str) -> str:
    s = R.sample(CATEGORY_PHRASES[cat], k=min(3, len(CATEGORY_PHRASES[cat]))) + list(extra) + R.sample(GENERIC, k=1)
    return ". ".join(x[0].upper() + x[1:] for x in s) + "."


FIN = "Online Financial Fraud"
# A. QuickProfit investment operation, rotated from .xyz to .top (same kit)
for i in range(8):
    bits = ["the group was called QuickProfit VIP 77", "they promised 8 percent daily returns"]
    if R.random() < 0.7:
        bits.append(R.choice(["they sent the link hxxps://quickprofit-trade[.]xyz/login", "website www.quickprofit-trade.xyz",
                              "trading site https://quickprofit-trade.xyz/invest"]))
    if R.random() < 0.6:
        bits.append("I paid to UPI id qpdesk77@ybl")
    if R.random() < 0.5:
        bits.append("tarang channel https://tarang.example/quickprofit_vip")
    if i in (2, 5):
        bits.append("I also called 98400 90001 which they said was their office")
    add(FIN, "Investment Scam", story("investment", *bits), upi="qpdesk77@ybl" if i % 3 == 0 else "", mobile="9840012345" if i % 4 == 0 else "")
for i in range(6):
    bits = ["they promised 9 percent daily returns on the Pro plan"]
    bits.append(R.choice(["link was quickprofit-trade(dot)top", "https://quickprofit-trade.top/deposit", "site quickprofit-trade.top"]))
    if R.random() < 0.6:
        bits.append("I transferred to qpro.desk5@axl through GPay")
    if R.random() < 0.4:
        bits.append("USDT sent to TXk3rC5mHq7zUeW8bN2pLsV9yJd4fGa6Qe wallet")
    add(FIN, "Investment Scam", story("investment", *bits))
# B. TaskHub task scam, rotated, sharing a mule UPI with some QuickProfit victims who were moved to "investment tasks"
for i in range(9):
    dom = "parttime-taskhub.site" if i < 5 else "taskhub-earn.online"
    upi = "taskhubfee@ybl" if i < 5 else "earnhub.fee@axl"
    wa = "9123456789" if i < 5 else "9234567801"
    bits = [f"they gave tasks on {R.choice(['https://' + dom + '/apply', dom])}", f"whatsapp {wa} coordinator"]
    if R.random() < 0.6:
        bits.append(f"registration fee paid to {upi}")
    if i in (1, 4, 7):
        bits.append("final deposit went to kavin.mule@okicici for the investment task")
    add(FIN, "Part Time Job Scam", story("task_job", *bits), mobile=wa if i % 2 else "")
for i in range(2):
    add(FIN, "Investment Scam", story("investment", "they moved me from tasks to a trading plan", "I paid kavin.mule@okicici on GPay"))
# C. Bank KYC phishing (invented bank) on two look-alike domains (same kit, same certificate)
for i in range(7):
    dom = "neithal-kyc-update.co" if i < 4 else "neithai-kyc-update.co"
    bits = [f"SMS link {R.choice(['http://' + dom, 'hxxp://' + dom.replace('.', '[.]')])}"]
    if R.random() < 0.5:
        bits.append(f"caller said he is bank manager from {R.choice(['7010203040', '7010203041'])}")
    add(FIN, "Phishing / KYC Fraud", story("kyc_banking", *bits))
# D. Fake police refund portal (invented state) (recovery scam)
for i in range(5):
    bits = ["after my earlier complaint someone said police recovered my money", "they gave link https://citizen-refund-cell.in"]
    if R.random() < 0.6:
        bits.append("asked processing fee to refunddesk.cell@ybl")
    if R.random() < 0.5:
        bits.append("officer whatsapp 9345612780")
    add(FIN, "Impersonation", story("digital_arrest" if "digital_arrest" in CATEGORY_PHRASES else "customer_care", *bits))
# E. InstaLoan (advert seen on a shared classifieds portal)
for i in range(5):
    bits = ["loan app link instaloan-now.in"]
    if R.random() < 0.6:
        bits.append("processing fee sent to A/c no 3344556677889 IFSC NTHB0004321")
    if i < 3:
        bits.append("I first saw the ad on shared-info-portal.in")
    add(FIN, "Loan App Fraud", story("loan", *bits))
# F. Rental fraud, unrelated operation, also advertising on the same portal (decoy bridge)
for i in range(4):
    bits = ["house owner posted the advertisement on www.shared-info-portal.in", f"advance paid to {R.choice(['armyrent.owner@oksbi', 'flatadvance22@ybl'])}"]
    if i < 2:
        bits.append("owner number 9988776655")
    add(FIN, "Rental Fraud", story("rental", *bits))
# G. Fake shop impersonating a brand
for i in range(4):
    add(FIN, "E-commerce Fraud", story("ecommerce", R.choice(["ordered from https://zuvano-festive-deals.shop", "website zuvano-festive-deals.shop sale"]),
                                         "I paid by card on the checkout page"))
# H. Cloaked reward site (content shown only on mobile)
for i in range(3):
    add(FIN, "Lottery Fraud", story("customer_care", "SMS said I won a prize, link cloak-rewards.click", "page opened only on my phone"))
# I. Decoy: a legitimate courier company line mentioned by unrelated victims
for cat in ("courier", "customer_care", "kyc_banking", "courier", "ecommerce"):
    add(FIN, "Other", story(cat, "I called the courier helpline 9840090001 to check", f"money went to {R.choice('abcdefgh')}{R.randint(100, 999)}x@paytm"))
# J. Capture failure cases
add(FIN, "Phishing / KYC Fraud", story("kyc_banking", "link secure-verify.site asked me to verify"))
add(FIN, "Lottery Fraud", story("customer_care", "offer link mega-offer-expired.in"))
add(FIN, "Lottery Fraud", story("customer_care", "prize link https://lucky-draw-winner.win/claim"))
# K. Background noise
for i in range(12):
    cat = R.choice(list(CATEGORY_PHRASES))
    extra = []
    if R.random() < 0.6:
        extra.append(f"paid to {R.choice('klmnoprstu')}{R.choice('aeiou')}{R.randint(10, 99)}{R.choice('xyz')}@{R.choice(['ybl', 'okaxis', 'paytm'])}")
    if R.random() < 0.5:
        extra.append(f"caller {phone()}")
    extra.append("I also called 1930 helpline")
    add(FIN, "Other", story(cat, *extra))

R.shuffle(rows)

# ---- write XLSX with title rows above the header (tests header detection) and CSV
from openpyxl import Workbook  # noqa: E402
wb = Workbook()
ws = wb.active
ws.title = "NCRP"
ws.append(["National Cyber Crime Reporting Portal – daily export (SYNTHETIC DEMO DATA)"])
ws.append([f"Generated {TODAY.isoformat()} – all persons, numbers and domains are fictional"])
ws.append(HEADER)
for r in rows:
    ws.append([r[h] for h in HEADER])
wb.save(HERE / "ncrp_sample.xlsx")
with open(HERE / "ncrp_sample.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=HEADER)
    w.writeheader()
    w.writerows(rows)

# ---- intelligence register seed
seed = {
    "register": [
        {"value": "quickprofit-trade.xyz", "status": "Previously Reported", "category": "fake_investment", "source": "Cyber Patrol desk register (sample)"},
        {"value": "quickprofit-trade.in", "status": "Previously Actioned", "category": "fake_investment", "source": "Cyber Patrol desk register (sample)",
         "action_detail": "79(3)(b) notice issued, domain suspended (sample record)"},
        {"value": "citizen-refund-cell.in", "status": "Under Monitoring", "category": "fake_gov", "source": "Cyber Patrol desk register (sample)"},
        {"value": "taskhubfee@ybl", "kind": "upi", "status": "Previously Reported", "source": "Cyber Patrol desk register (sample)"},
    ],
    "blacklist": [
        {"value": "neithal-kyc-update.co", "source": "Internal blocklist (sample)", "reason": "bank KYC phishing", "confidence": 0.95, "status": "Confirmed Blacklisted"},
        {"value": "quickprofit-trade.in", "source": "Internal blocklist (sample)", "reason": "investment fraud", "confidence": 0.9, "status": "Confirmed Blacklisted"},
        {"value": "parttime-taskhub.site", "source": "Partner feed (sample)", "reason": "task fraud reports", "confidence": 0.6, "status": "Reported"},
    ],
}
(HERE / "intel_seed.json").write_text(json.dumps(seed, indent=2), encoding="utf-8")


def fx(registrar, created, ip, ns, org, asn, issuer, cert_days, fp, privacy=True, mx=None, abuse="abuse@registrar.example"):
    return {
        "rdap": {"registrar": registrar, "created_days_ago": created, "expires_in_days": 365 - created % 365, "status": ["client transfer prohibited"],
                 "abuse_email": abuse, "privacy_protected": privacy, "registrant": {"org": "Privacy service (sample)"} if privacy else {"org": "Sample Org"}},
        "dns": {"A": [ip], "NS": ns, "MX": mx or []}, "ip": ip,
        "asn": {"asn": asn, "org": org, "country": "IN" if "IN" in asn else "US"},
        "tls": {"issuer": issuer, "issued_days_ago": cert_days, "fingerprint": fp, "self_signed": False, "hostname_mismatch": False},
    }


fixtures = {
    "quickprofit-trade.xyz": fx("NameCheapish Registrar (sample)", 41, "203.0.113.10", ["ns1.bulkdns-host.net", "ns2.bulkdns-host.net"], "Sample VPS Hosting", "AS64500", "R3 Free CA (sample)", 20, "aa11" * 16),
    "quickprofit-trade.top": fx("NameCheapish Registrar (sample)", 6, "203.0.113.10", ["ns1.bulkdns-host.net", "ns2.bulkdns-host.net"], "Sample VPS Hosting", "AS64500", "R3 Free CA (sample)", 5, "aa22" * 16),
    "parttime-taskhub.site": fx("Budget Domains (sample)", 75, "198.51.100.20", ["ns1.cheapdnshost.net", "ns2.cheapdnshost.net"], "Offshore Hosting (sample)", "AS64501", "R3 Free CA (sample)", 30, "bb11" * 16),
    "taskhub-earn.online": fx("Budget Domains (sample)", 12, "198.51.100.21", ["ns1.cheapdnshost.net", "ns2.cheapdnshost.net"], "Offshore Hosting (sample)", "AS64501", "R3 Free CA (sample)", 10, "bb22" * 16),
    "neithal-kyc-update.co": fx("Budget Domains (sample)", 9, "192.0.2.44", ["ana.ns.cloudflare.com", "rick.ns.cloudflare.com"], "Sample Cloud Hosting", "AS64502", "R3 Free CA (sample)", 8, "cc11" * 16),
    "neithai-kyc-update.co": fx("Budget Domains (sample)", 3, "192.0.2.44", ["ana.ns.cloudflare.com", "rick.ns.cloudflare.com"], "Sample Cloud Hosting", "AS64502", "R3 Free CA (sample)", 2, "cc11" * 16),
    "citizen-refund-cell.in": fx("IN Registrar (sample)", 18, "104.21.44.10", ["ana.ns.cloudflare.com", "rick.ns.cloudflare.com"], "Cloudflare, Inc.", "AS13335", "Google Trust Services (sample)", 15, "dd11" * 16),
    "instaloan-now.in": fx("IN Registrar (sample)", 120, "104.21.87.3", ["ana.ns.cloudflare.com", "rick.ns.cloudflare.com"], "Cloudflare, Inc.", "AS13335", "Google Trust Services (sample)", 60, "ee11" * 16),
    "shared-info-portal.in": fx("IN Registrar (sample)", 2900, "198.51.100.200", ["ns1.portalhost.net", "ns2.portalhost.net"], "Portal Hosting (sample)", "AS64510", "DigiCert-like CA (sample)", 200, "ff11" * 16, privacy=False, mx=["mail.shared-info-portal.in"]),
    "zuvano-festive-deals.shop": fx("Budget Domains (sample)", 14, "104.21.87.3", ["ana.ns.cloudflare.com", "rick.ns.cloudflare.com"], "Cloudflare, Inc.", "AS13335", "R3 Free CA (sample)", 13, "ab12" * 16),
    "cloak-rewards.click": fx("Budget Domains (sample)", 5, "203.0.113.77", ["ns1.bulkdns-host.net", "ns2.bulkdns-host.net"], "Sample VPS Hosting", "AS64500", "R3 Free CA (sample)", 4, "ac12" * 16),
    "secure-verify.site": fx("Budget Domains (sample)", 30, "203.0.113.90", ["ns1.bulkdns-host.net", "ns2.bulkdns-host.net"], "Sample VPS Hosting", "AS64500", "R3 Free CA (sample)", 25, "ad12" * 16),
    "mega-offer-expired.in": {"rdap": {"registrar": "IN Registrar (sample)", "created_days_ago": 400, "expires_in_days": -10, "status": ["redemption period"]},
                              "dns": {"A": ["192.0.2.250"], "NS": ["ns1.parking-sample.net"], "MX": []}, "ip": "192.0.2.250",
                              "asn": {"asn": "AS64511", "org": "Parking Service (sample)", "country": "US"}, "tls": {"missing": True, "error": "no certificate"}},
}
(HERE / "intel_fixtures.json").write_text(json.dumps(fixtures, indent=2), encoding="utf-8")
print(f"wrote {len(rows)} complaints, {len(seed['register'])} register rows, {len(seed['blacklist'])} blacklist rows, {len(fixtures)} fixtures")
