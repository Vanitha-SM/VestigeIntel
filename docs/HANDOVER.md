# Handover guide

This is for whoever continues the project. It assumes Python knowledge, nothing else.

## 1. Run it
```
.\setup.ps1                 # or ./setup.sh
.venv\Scripts\python.exe run.py
```
`run.py` creates the database and accounts (`data/initial_credentials.txt`), starts the offline replica
sites on port 8765 (when `demo_hosts.enabled`), and serves the UI/API on port 8000. API docs: `http://127.0.0.1:8000/docs`.

To start from a clean slate, stop the server and delete `data/`.

## 2. Project map
```
run.py                     entry point
config/                    ALL tunable behaviour (YAML, editable in Admin > Configuration)
  settings.yaml            network switches, demo replicas, planner caps, LLM, roles/permissions, threat feeds
  linking.yaml             evidence weights, tiers, specificity, decoy rules     <- campaign linking
  scoring.yaml             website red-flag rules, groups, floors, levels, actions
  payment_flags.yaml       the 16 payment red flags
  categories.yaml          website types + fraud types (keywords, signals)
  known_legit.yaml         helplines, platform domains, UPI PSP handles, gateways, CDN ranges, protected brands
  notice_templates.yaml    draft notice wording (placeholder for the Legal Section)
vestige/
  ingest.py                XLSX/CSV parsing, header detection, NCRP column aliases
  normalize.py             de-obfuscation (hxxp, [.], (dot), (at)) with source-offset mapping
  extract.py               indicator extraction + complainant/suspect roles + LLM grounding
  text.py                  identifier masking, TF-IDF similarity, keyword classifier
  llm.py                   optional Ollama adapter (extraction proposals, type recommendation)
  register.py              intelligence register, blacklist import/feeds, domain status, look-alikes
  lookalike.py             TLD swap, typo, transposition, homoglyph, brand-in-label
  capture.py               SSRF-guarded HTTP fetch, Playwright screenshots, failure reasons, QR decode, TLS
  page.py                  passive page analysis (forms, sensitive fields, claims, contacts, assets)
  kitdna.py                Kit DNA fingerprint (SimHash of page structure)
  planner.py               bounded follow-up planner (agentic step), evidence storage
  domain_intel.py          RDAP, DNS, ASN, CDN, TLS (live) or labelled fixtures (offline); history
  payments.py              payment modes, 16 payment flags, payment table
  rules.py                 declarative rule engine used by scoring.yaml / payment_flags.yaml
  risk.py                  website facts, risk profile, floors, type recommendation
  linking.py               evidence-explained campaign linker + baselines
  questions.py             ranks open officer questions and previews each answer
  pipeline.py              orchestration, assessment, linker DB adapter, background jobs
  notices.py               DOCX/PDF drafts, approval (four-eyes)
  monitor.py               re-capture + change alerts (+ optional scheduler)
  export.py                Section C records, CSV/XLSX
  audit.py                 hash-chained audit log and evidence register
  auth.py                  accounts, PBKDF2, sessions, permissions
  api.py                   FastAPI routes; serves web/
  synth.py                 synthetic complaint generator (demo + benchmark)
web/                       no-build UI (index.html, app.js, styles.css)
mock_sites/server.py       fictional replica sites for the offline demo (steps and timings: docs/DEMO.md)
sample_data/               make_sample.py -> ncrp_sample.xlsx, intel_seed.json, intel_fixtures.json
bench/evaluate.py          benchmark vs baselines + ablations
bench/questions.py         officer-question order vs random (dev and held-out seeds)
bench/extraction.py        messy-text extraction, rules alone or with a local model
tools/export_training_data.py   officer-verified labels -> JSONL (for model training)
tests/                     pytest
```

## 3. Common changes (no code)
| Task | Where |
|---|---|
| Add a website red flag | `scoring.yaml` → `rules:` add `{id, group, name, weight, requires, when, reason}`. Facts available: see `risk.build_facts` and `payments.analyse` (names like `page.sensitive_fields`, `domain.age_days`, `payment.crypto_only`). |
| Change weights / risk thresholds / floors | `scoring.yaml`, `payment_flags.yaml` |
| Add a fraud category or website type | `categories.yaml` (also add a notice template mapping in `notice_templates.yaml` if needed) |
| Add a blacklist source | UI: Intelligence → Import authorised blacklist; or `settings.yaml → threat_feeds` for URL feeds |
| Add a known helpline / platform / PSP handle / brand | `known_legit.yaml` |
| Tune linking | `linking.yaml` (then run `python -m bench.evaluate` to see the effect) |
| Add a role or change permissions | `settings.yaml → roles` |
Every save through Admin → Configuration is validated, audited and triggers a re-assessment.

## 4. Where model training plugs in (none is required to run)
The system is deliberately rules-first so it works on day one; trained models can replace or assist three
narrow functions without touching the rest:

| Function | Current implementation | Replace / extend | Training data |
|---|---|---|---|
| Indicator extraction from narratives | patterns + context cues (`extract.py`), optional LLM proposals grounded to the source (`llm.propose_indicators` + `extract.ground`) | add a NER model that returns `{type, value, role}` and feed it through `extract.ground` (keeps the "must exist in source" guarantee) | `indicator_labels.jsonl` (officer-rejected extractions are negatives) |
| Website type / fraud type recommendation | keyword + signal classifier (`risk.recommend_type`), a fine-tuned local model shown beside it (`llm.types_for`) | point `llm.types.model` at another model after measuring it with `bench/suggestions.py`, and update `measured` | `website_labels.jsonl` (officer final labels) |
| Linking weights | hand-set in `linking.yaml` | learn per-evidence weights from officer link decisions; write them back into `linking.yaml` | `link_labels.jsonl` |

Human-written complaints are collected with `tools/dataset.py` (see `dataset/README.md`).
Export the labels at any time: `python tools/export_training_data.py` → `data/training/`.
Rules of the road: risk scoring stays rule-based and configurable (requirement h/j); the LLM/model only
recommends website and fraud type; every value a model proposes must be found in the source text.

### The local model
**Type suggestions** (`llm.types` in `settings.yaml`, on). Needs Ollama running with `vestige-types:latest`, which is built on this machine
(see `training/README.md`) and is not in the repository. Without it the rules answer alone and the dashboard says so.
Both answers are shown when they differ, and an officer confirms one. Its scores come from AI-generated test data only (`MODEL_TEST_PLAN.md`).

**Extra indicators from complaint text** (`llm.enabled`, off). Measure a model first: `python -m bench.extraction --model <name>`. qwen3:4b,
untrained, did not improve on the rules (`BENCHMARK.md`). Proposed values not literally present in the complaint are rejected and counted.

## 5. Going live checklist
1. `demo_hosts.enabled: false` (or delete the block).
2. `network.allow_live_lookups: true` for RDAP/DNS/ASN/TLS and feeds (outbound DNS + HTTPS needed).
3. `network.allow_external_capture: true` **only** with legal authorisation; run the capture host on a segregated network whose egress firewall blocks private, link-local and metadata ranges. The in-app address check resolves names before connecting, but the HTTP client and Chromium resolve again, so a DNS-rebinding domain could still switch address between check and connect; the firewall closes that gap.
4. Replace the notice wording with Legal-Section-approved text; set the authority block.
5. Change all initial passwords (Admin → users / *Change my password*), delete `data/initial_credentials.txt`.
6. Back up `data/` (SQLite DB + evidence vault). Paths inside are relative, so the folder can be moved.
7. For scheduled monitoring set `monitoring.interval_minutes` (e.g. 360).

## 6. Known limitations / next steps
* Narrative NLP is English + Tanglish keyword/TF-IDF based; no Tamil-script NLP model is claimed.
* Kit DNA is a structural SimHash; very small pages (< 25 structural features) are deliberately not fingerprinted.
* Historical DNS/IP comes from our own monitoring observations; plug an authorised passive-DNS source into `domain_intel.lookup` if available.
* Certificate Transparency early-warning (from VAER's idea) is not implemented; it fits as a scheduled job that feeds new look-alike domains into `register` and the capture queue.
* SQLite and one background worker suit one desk; for several concurrent desks, move to PostgreSQL (schema in `db.py`) and a job queue. Hash-chain appends are serialised with a thread lock + `BEGIN IMMEDIATE`, which is safe for one process; a multi-process deployment needs the same serialisation in the database.
* Admin config edits are validated (required sections, rule operators, role permissions, loopback-only demo target) and written atomically; if a file is ever broken on disk, restore it from version control.
* Benchmark numbers come from our own synthetic generator; re-run `bench.evaluate` on a labelled sample of real complaints before quoting figures externally.
