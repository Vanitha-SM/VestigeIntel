"""Synthetic NCRP-style complaint generator (demo dataset + linking benchmark).

Models what makes real linking hard:
  * operations ROTATE identifiers in waves (new UPI, phone, domain) but keep their kit and script;
  * victims report only part of what they saw, often obfuscated (hxxp, [.], spaced phone numbers);
  * DECOYS: a legitimate business number mentioned by unrelated victims, and a shared classifieds
    portal referenced by two unrelated operations;
  * SHARED INFRASTRUCTURE: many sites sit behind the same CDN IPs / nameservers;
  * one operation runs two scam types through the same mule UPI (must stay linked).
All names, numbers and domains are invented. No real personal data.
"""
from __future__ import annotations

import random
import string

CATEGORY_PHRASES = {
    "investment": [
        "I saw an advertisement on Instagram about share market tips",
        "they added me to a WhatsApp group where members posted profit screenshots",
        "initially I invested a small amount and got returns",
        "later they asked me to invest more money to unlock withdrawal",
        "when I tried to withdraw they asked for tax and service charges",
        "the trading app showed huge profit but withdrawal was not possible",
        "avanga sonna maari panam invest panninen, profit varum nu sonnaanga",
        "they said IPO allotment is guaranteed for VIP members",
    ],
    "task_job": [
        "I received a message offering a part time job from home",
        "the task was to like YouTube videos and give hotel ratings",
        "they paid a small commission for the first tasks",
        "then they asked me to do prepaid tasks by depositing money",
        "they said my task account is frozen and asked more money to release it",
        "velai kidaikkum nu sonnaanga, registration fee kattunga nu sonnaanga",
        "the coordinator on telegram gave daily task lists",
    ],
    "loan": [
        "I applied for an instant loan through an app",
        "they asked for processing fee and insurance charges before disbursal",
        "the loan amount was never credited to my account",
        "they started harassing my contacts with morphed photos",
        "loan approve aagidum nu sonnaanga, fee kattina apram phone switch off",
    ],
    "rental": [
        "I was looking for a house for rent near my office",
        "the owner said he is posted in the army and cannot meet in person",
        "he asked for advance and gate pass charges",
        "after paying the advance he stopped responding",
        "veedu vaadagaikku advance anuppa sonnaanga",
    ],
    "courier": [
        "I got a call saying my parcel was held at customs",
        "they said illegal items were found in the parcel in my name",
        "the call was transferred to a person claiming to be a police officer",
        "they asked me to transfer money for verification to avoid arrest",
        "parcel la drugs irukku nu bayamuruthinaanga",
    ],
    "kyc_banking": [
        "I got an SMS that my bank account will be blocked due to pending KYC",
        "I clicked the link and entered my net banking details",
        "money was debited after I shared the OTP",
        "the page looked exactly like the bank website",
        "KYC update pannalana account block aagum nu message vandhuchu",
    ],
    "ecommerce": [
        "I ordered a mobile phone from a website offering a big discount",
        "after payment the product was never delivered",
        "the website stopped working after a few days",
        "customer care number did not respond after the order",
    ],
    "customer_care": [
        "I searched for a customer care number on Google for a refund",
        "the person asked me to install a screen sharing app",
        "money was debited from my account while he was guiding me",
        "refund tharen nu sonnaanga, apram account la irundhu panam pochu",
    ],
}
GENERIC = [
    "I lost my hard earned money and request action",
    "please help me recover the amount",
    "I have attached the screenshots with this complaint",
    "this happened over the last two weeks",
    "I realised later that it was a fraud",
    "kindly take necessary action",
    "naan romba nambi panam anuppinen",
]
DISTRICTS = ["Chennai", "Coimbatore", "Madurai", "Tiruchirappalli", "Salem", "Tirunelveli", "Vellore", "Erode"]
PSP = ["ybl", "okaxis", "oksbi", "paytm", "ibl", "axl", "okicici"]
CDN_IPS = ["104.21.44.10", "104.21.87.3", "172.67.150.21", "172.67.199.4", "188.114.97.7"]
CDN_NS = "ana.ns.cloudflare.com|rick.ns.cloudflare.com"


def _rand_phone(r: random.Random) -> str:
    return str(r.choice("6789")) + "".join(r.choice(string.digits) for _ in range(9))


def _rand_word(r: random.Random, n: int = 6) -> str:
    return "".join(r.choice("abcdefghijklmnoprstuvwy") for _ in range(n))


def _surface_url(r: random.Random, domain: str, path: str) -> str:
    style = r.random()
    if style < 0.35:
        return f"https://{domain}/{path}"
    if style < 0.55:
        return f"hxxps://{domain.replace('.', '[.]', 1)}/{path}"
    if style < 0.75:
        return f"www.{domain}"
    if style < 0.9:
        return domain
    return f"http://{domain}/{path}"


def _surface_phone(r: random.Random, p: str) -> str:
    s = r.random()
    if s < 0.4:
        return p
    if s < 0.7:
        return f"+91 {p[:5]} {p[5:]}"
    if s < 0.85:
        return f"0{p[:5]}-{p[5:]}"
    return f"+91{p}"


class Operation:
    def __init__(self, r: random.Random, op_id: str, category: str, waves: int, size: int,
                 domain_stem: str, tld_pool: list[str], extra_category: str | None = None, cdn: bool = True):
        self.id, self.category, self.extra_category, self.size = op_id, category, extra_category, size
        self.script = [
            f"the group was called {domain_stem.title().replace('-', ' ')} {r.randint(10, 99)}",
            f"they promised {r.randint(3, 15)} percent {r.choice(['daily', 'weekly'])} returns" if category == "investment"
            else f"the agent introduced herself as {r.choice(['Priya', 'Anjali', 'Divya', 'Kavya', 'Sneha'])} from the {domain_stem.replace('-', ' ')} team",
            f"they used the code word {_rand_word(r, 5).upper()} for every payment",
        ]
        kit = r.getrandbits(64)
        self.mule = f"{_rand_word(r, 5)}{r.randint(10, 99)}@{r.choice(PSP)}"
        self.waves = []
        for w in range(waves):
            dom = f"{domain_stem}.{tld_pool[w % len(tld_pool)]}" if w < len(tld_pool) else f"{domain_stem}{w}.{tld_pool[0]}"
            k = kit
            for _ in range(r.randint(0, 3)):
                k ^= 1 << r.randrange(64)
            self.waves.append({
                "domain": dom,
                "upi": [f"{_rand_word(r, 6)}{r.randint(1, 99)}@{r.choice(PSP)}" for _ in range(r.randint(1, 2))],
                "phone": _rand_phone(r),
                "telegram": f"{domain_stem.replace('-', '_')}_{_rand_word(r, 3)}",
                "account": "".join(r.choice(string.digits) for _ in range(r.choice([11, 12, 14]))),
                "ip": r.choice(CDN_IPS) if cdn and r.random() < 0.7 else f"45.{r.randint(10, 250)}.{r.randint(0, 255)}.{r.randint(1, 254)}",
                "ns": CDN_NS if cdn and r.random() < 0.7 else f"ns1.{_rand_word(r)}host.com|ns2.{_rand_word(r)}host.com",
                "cert": "%016x" % r.getrandbits(64),
                "kit": "%016x" % k,
            })


def _compose(r: random.Random, category: str, script: list[str] | None, mentions: list[str]) -> str:
    sents = r.sample(CATEGORY_PHRASES[category], k=min(len(CATEGORY_PHRASES[category]), r.randint(2, 4)))
    if script and r.random() < 0.7:
        sents += r.sample(script, k=r.randint(1, 2))
    sents += mentions
    r.shuffle(sents)
    sents += r.sample(GENERIC, k=r.randint(1, 2))
    return ". ".join(s[0].upper() + s[1:] for s in sents) + "."


def generate(seed: int = 7, n_noise: int = 60) -> dict:
    """Return {'complaints': [...], 'sites': {domain: attrs}} with ground truth."""
    r = random.Random(seed)
    ops = [
        Operation(r, "OP-INVEST-A", "investment", 3, 26, "quickprofit-trade", ["xyz", "top", "online"]),
        Operation(r, "OP-INVEST-B", "investment", 2, 14, "alpha-bulls-club", ["site", "vip"]),
        Operation(r, "OP-TASK-A", "task_job", 3, 22, "parttime-taskhub", ["site", "online", "click"], extra_category="investment"),
        Operation(r, "OP-TASK-B", "task_job", 1, 10, "daily-earn-desk", ["in"]),
        Operation(r, "OP-LOAN", "loan", 2, 14, "instaloan-now", ["in", "co"]),
        Operation(r, "OP-RENT", "rental", 1, 9, "army-rentals", ["in"], cdn=False),
        Operation(r, "OP-COURIER", "courier", 2, 12, "customs-clearance-desk", ["in", "online"]),
        Operation(r, "OP-KYC", "kyc_banking", 2, 16, "sbi-kyc-update", ["co", "info"]),
        Operation(r, "OP-SHOP", "ecommerce", 1, 10, "festive-mega-deals", ["shop"]),
    ]
    decoy_contact = "9840090001"          # a legitimate business line mentioned by unrelated victims
    shared_portal = "shared-info-portal.in"  # a classifieds portal used by two unrelated operations
    complaints, sites, n = [], {}, 0

    def cid() -> str:
        nonlocal n
        n += 1
        return f"NCRP-{31120000 + n}"

    for op in ops:
        per_wave = [op.size // len(op.waves)] * len(op.waves)
        per_wave[-1] += op.size - sum(per_wave)
        for wi, (wave, count) in enumerate(zip(op.waves, per_wave)):
            sites[wave["domain"]] = {"ip": wave["ip"], "ns": wave["ns"], "cert": wave["cert"], "kit": wave["kit"], "operation": op.id}
            for _ in range(count):
                cat = op.extra_category if op.extra_category and r.random() < 0.4 else op.category
                truth, mentions = [], []
                if r.random() < 0.6:
                    u = _surface_url(r, wave["domain"], r.choice(["login", "invest", "task", "apply", "pay", "home"]))
                    mentions.append(f"they sent the link {u}")
                    truth += [("domain", wave["domain"])]
                for upi in wave["upi"]:
                    if r.random() < 0.5:
                        mentions.append(f"I paid to UPI id {upi}")
                        truth.append(("upi", upi))
                if op.extra_category and r.random() < 0.5:
                    mentions.append(f"final payment went to {op.mule} on GPay")
                    truth.append(("upi", op.mule))
                if r.random() < 0.45:
                    mentions.append(f"they called me from {_surface_phone(r, wave['phone'])}")
                    truth.append(("phone", "+91" + wave["phone"]))
                if r.random() < 0.35 and op.category in ("investment", "task_job"):
                    mentions.append(f"the telegram channel was @{wave['telegram']}")
                    truth.append(("telegram", wave["telegram"]))
                if r.random() < 0.25:
                    mentions.append(f"I transferred to A/c no {wave['account']} IFSC SBIN0001234")
                    truth.append(("bank_account", wave["account"]))
                if op.id == "OP-INVEST-A" and r.random() < 0.25:
                    mentions.append(f"I also called {_surface_phone(r, decoy_contact)} which they said was their office")
                    truth.append(("phone", "+91" + decoy_contact))
                if op.id in ("OP-LOAN", "OP-RENT") and r.random() < 0.4:
                    mentions.append(f"I first saw the ad on {shared_portal}")
                    truth.append(("domain", shared_portal))
                if r.random() < 0.3:
                    mentions.append(f"my mobile number is {_rand_phone(r)}")
                if r.random() < 0.15:
                    mentions.append("I also called 1930 helpline")
                complaints.append({
                    "complaint_id": cid(), "campaign": op.id, "category": cat, "wave": wi,
                    "narrative": _compose(r, cat, op.script, mentions), "truth": truth,
                    "district": r.choice(DISTRICTS),
                })

    noise_cats = list(CATEGORY_PHRASES)
    for i in range(n_noise):
        cat = r.choice(noise_cats)
        truth, mentions = [], []
        if r.random() < 0.5:
            d = f"{_rand_word(r, 7)}-{r.choice(['deal', 'help', 'earn', 'loan', 'pay'])}.{r.choice(['in', 'com', 'xyz', 'site'])}"
            sites[d] = {"ip": r.choice(CDN_IPS) if r.random() < 0.6 else f"103.{r.randint(10, 250)}.{r.randint(0, 255)}.{r.randint(1, 254)}",
                        "ns": CDN_NS if r.random() < 0.6 else f"ns1.{_rand_word(r)}.net|ns2.{_rand_word(r)}.net",
                        "cert": "%016x" % r.getrandbits(64), "kit": "%016x" % r.getrandbits(64), "operation": None}
            mentions.append(f"the website was {_surface_url(r, d, 'home')}")
            truth.append(("domain", d))
        if r.random() < 0.6:
            u = f"{_rand_word(r, 6)}{r.randint(1, 99)}@{r.choice(PSP)}"
            mentions.append(f"I paid to {u}")
            truth.append(("upi", u))
        if r.random() < 0.5:
            p = _rand_phone(r)
            mentions.append(f"the caller number was {_surface_phone(r, p)}")
            truth.append(("phone", "+91" + p))
        if i < 7:  # decoy: unrelated victims mention the same legitimate business line
            mentions.append(f"I contacted {_surface_phone(r, decoy_contact)} for help")
            truth.append(("phone", "+91" + decoy_contact))
        if 7 <= i < 10:
            mentions.append(f"I found the number on {shared_portal}")
            truth.append(("domain", shared_portal))
        complaints.append({
            "complaint_id": cid(), "campaign": None, "category": cat, "wave": 0,
            "narrative": _compose(r, cat, None, mentions), "truth": truth, "district": r.choice(DISTRICTS),
        })
    sites[shared_portal] = {"ip": "203.0.113.50", "ns": "ns1.portalhost.net|ns2.portalhost.net",
                            "cert": "a1b2c3d4e5f60718", "kit": "%016x" % r.getrandbits(64), "operation": None}
    r.shuffle(complaints)
    return {"complaints": complaints, "sites": sites, "seed": seed}
