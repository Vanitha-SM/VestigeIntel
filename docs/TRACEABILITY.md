# Requirement traceability

Status: **Done** = implemented and exercised in the demo/tests; **Partial** = implemented with a stated limit; **Config** = works once a live source is enabled.

| Req | Item | Status | Where / notes |
|---|---|---|---|
| a | Read daily XLSX/CSV; Crime Additional Information + suspect fields | Done | `ingest.py` (header row detected in first 15 rows, NCRP column aliases, problems reported per row, duplicate IDs skipped, file SHA-256 recorded) |
| b | URLs, domains, social profile URLs, Instagram, Facebook, Telegram, WhatsApp links/numbers, emails, phones, payment IDs/links, other identifiers | Done | `extract.py`: + UPI deep links, bank accounts with IFSC, crypto wallets (ETH/TRON/BTC), APK names, gift-card requests; de-obfuscation with source offsets |
| b | Keyword patterns + NLP + local LLM | Done / Config | patterns + context-cue NLP + TF-IDF; Ollama adapter (`llm.py`) with source grounding, off by default |
| c | Previously reported domains, repeated URLs/handles/payment IDs | Done | `register.domain_status`, `register.repeated`, campaign links; "Previously Reported" = earlier batch/register/feed |
| c | Look-alike, TLD and typo variations; previously identified fraud sites; blacklisted; infra association | Done | `lookalike.py` (TLD swap, edit distance, transposition, homoglyph, brand-in-label) vs protected brands *and* known register/blacklist domains |
| c | Status New / Previously Reported / Blacklisted / Under Monitoring / Previously Actioned / Whitelisted or Benign | Done | `register.DOMAIN_STATUSES` |
| d | Open in controlled environment, screenshot, actual + final URL, time, HTTP/HTTPS status, redirects, SHA-256, local storage, visible text, elements | Done | `capture.py`, `planner.py`, `page.py`; fresh Chromium context per capture; SSRF checks every hop |
| d | Failure reasons (unavailable, login, private, suspended, denied, CAPTCHA, geo, timeout, expired, DNS) | Done | `capture.FAILURES` + body signatures (heuristic for platform-specific pages) |
| d | No transactions / no sensitive submissions | Done | no interaction at all; POST never issued; downloads disabled |
| e | Registrar, registration, created/expiry, status, abuse/legal email, DNS, NS, MX, IP, hosting org, ASN, CDN, TLS issuer/validity | Config | live RDAP/DNS/Team-Cymru/TLS in `domain_intel.py`; offline demo uses labelled fixtures |
| e | Historical DNS/IP | Partial | from our own monitoring observations (`intel_history`); no third-party passive DNS wired |
| f | Blacklist match with source, date, reason, confidence, prior complaints, prior action, related blacklisted domains; Confirmed/Reported/Suspected/Not Found/Unknown | Done | `register.blacklist_status`, Intelligence tab; authorised list import + configurable feeds; match treated as indicator, not verdict |
| g | Payment modes (UPI, UPI QR, bank, IMPS/NEFT/RTGS, card, net banking, gateway, wallets, crypto, gift cards, links, QR, international, other) | Done | `payments.MODES`, QR decoded passively (`capture.decode_qr`) |
| g | 16 payment red flags | Done | `config/payment_flags.yaml`; heuristic flags say so in their reason |
| h | Payment table + configurable weighted Payment Risk % + reasons + verification | Done | Payment tab; per-flag confirm/dismiss and website verification |
| i | Website Risk Profile: domain/infra, content, payment, intel red flags | Done | `config/scoring.yaml` (35 rules); infra-change rules need ≥2 monitoring captures |
| j | Number of flags, applicable criteria, weighted score, %, level, reasons; configurable | Done | Risk profile tab; floors and not-assessed listed |
| k | Website/fraud type classification (21 types) using listed inputs | Done / Partial | keyword + signal classifier over narrative, page text, URL, forms, impersonation signals; LLM recommendation optional. Domain age, infra and similarity feed the risk profile shown beside it rather than the classifier |
| l | Accept / reject / modify / other category / further examination / benign / remarks / evidence / confirm flags | Done | Verify tab; flags confirm/dismiss; original AI recommendation retained |
| m | Related domains, shared hosting/NS/certificate, infra clusters, related payment infra, redirect/page-referenced domains | Done / Partial | `domain_intel.infra_neighbours`, linking evidence, planner `related_domains`; registrant-pattern correlation limited to what RDAP exposes |
| n | Evidence: URL, final URL, screenshot, time, title, text, payment method/gateway/IDs, QR image, HTML, source reference | Done | captures + evidence vault (hash chain) |
| o | Draft 79(3)(b) notice, category template, DOCX + PDF, human-verified classification | Done | `notices.py`; four-eyes approval; never sent |
| p | Periodic checks: IP, DNS, hosting, registrar, TLS, content, gateway, payment IDs, related domains, blacklist, availability; alerts; CSV/XLSX | Done | `monitor.py` (manual or `interval_minutes` scheduler) |
| C | Consolidated record fields | Done | `export.FIELDS` (+ campaign, domain status, screenshot hash, payment %) |
| D | Local; local LLM; explainability; evidence integrity + access control; configurable scoring; add categories/rules/sources without code; human verification mandatory | Done | see README "Safety and legal guardrails" |

### Beyond the requirement
* Evidence-explained, tiered, decoy-aware **campaign linking** with officer overrides and a benchmark vs baselines.
* **Kit DNA** to follow operations across rotated domains; **bounded planner** with logged decisions.
* **Training-data export** of officer decisions for future model work (`tools/export_training_data.py`).
