# Vestige Intel

**Evidence-explained campaign intelligence for cyber patrolling.**
Built for the TN Police Hackathon 2026 problem statement *Agentic AI for Cyber Patrolling & Digital Intelligence*.

A blocked fraud operation comes back with a new domain, UPI ID and phone number while keeping its
site template and its script. Vestige Intel reads the daily NCRP export, extracts the indicators,
captures read-only evidence, scores every website with configurable rules, and groups complaints
into **suspected campaigns where every link explains itself and decoys cannot silently merge
unrelated operations**. Every finding is a recommendation; officers accept, reject or modify it.

Everything runs on one machine: Python + SQLite + a browser UI. No cloud services, no paid APIs,
no model training required.



## What is new (and measured)

| Idea | What it does | Where |
|---|---|---|
| **Typed, specificity-weighted links** | Each link lists its evidence (type, value, weight). Known helplines, platform domains, the Wing's whitelist, CDN IPs and mass-hosting nameservers count for little. | `vestige/linking.py`, `config/linking.yaml` |
| **Repeated payment IDs stay strong** | A UPI ID in 40 complaints is the strongest sign of a large operation, so payment identifiers are never down-weighted for frequency. | `linking.yaml: decoy.exempt_kinds` |
| **Decoy flagging without down-weighting** | An identifier that joins complaints with clearly different narratives is *flagged* for officer review, and so is a page layout that several websites share. A link resting **only** on a flagged identifier merges campaigns only if corroborated (already joined by other evidence, or nearly identical wording); otherwise it is held as a **pending-review bridge**. | `Linker.run` steps 2 and 5 |
| **Tiered links** | One strong identifier = *suspected*; two independent kinds of evidence = *strong*. Weak links are shown for context only. | `Linker._tier` |
| **Following rotation** | Kit DNA (text-free page-structure fingerprint), look-alike sibling domains and identifier-masked narrative similarity link waves of an operation that rotated its identifiers. Site attributes reached through the *same* domain are not double-counted. | `kitdna.py`, `lookalike.py`, `text.py` |
| **Ranked officer questions** | Links the system can't settle become questions, ordered by expected effect. Each shows exactly which complaints either answer would merge or split. Similar wording alone never merges two groups; it raises a question. | `vestige/questions.py`, Campaigns screen |
| **Confirmed ownership** | A phone, payment ID, account, e-mail or handle links complaints, or appears in a notice, only after an officer confirms it is the suspect's. The most-shared details come first. Website domains link without it. | `vestige/ownership.py`, Confirm details screen |
| **Officer control** | Remove/confirm any link; mark a contact as genuine, shared (never links alone) or decoy (ignored everywhere); campaigns recompute in well under a second. | Campaigns screen, `/api/links/override` |
| **Bounded planner** | Every URL gets a read-only primary capture; the planner then *chooses* follow-ups (mobile profile for cloaking, same-site payment pages, QR decoding, RDAP/DNS/TLS) within caps and logs every decision with its reason. | `vestige/planner.py` |

### Benchmark (synthetic, 5 seeds, ~193 complaints each) — `python -m bench.evaluate`

| System | Precision | Recall | F1 | Misplaced complaints |
|---|---:|---:|---:|---:|
| **Vestige (tiered, decoy-aware)** | **1.000** | 0.833 | **0.906** | **0.0** |
| Connected-component (any shared value) | 0.091 | 0.899 | 0.164 | 120.2 |
| Connected-component (complaint identifiers only) | 0.687 | 0.814 | 0.745 | 18.8 |
| Infrastructure-only | 0.079 | 0.288 | 0.123 | 75.8 |

In a simulation on 20 held-out datasets, five officer answers in ranked order lifted F1 from 0.909 to 0.951, against 0.929 in random order.
A simple largest-group-first order did nearly the same (0.947). On one generated file of 1,000 complaints, F1 was 0.917. Ablations, method and caveats (we wrote the generator too) are in [docs/BENCHMARK.md](docs/BENCHMARK.md).

---

## Quick start

Windows (PowerShell):
```powershell
.\setup.ps1                          # venv + dependencies + Chromium for screenshots
.\.venv\Scripts\python.exe run.py    # http://127.0.0.1:8000
```
Linux/macOS: `./setup.sh` then `.venv/bin/python run.py`.

On first run three accounts are created and their passwords written to `data/initial_credentials.txt`:

| User | Role | Can |
|---|---|---|
| `analyst` | analyst | ingest, review, capture, draft notices, export, view evidence |
| `officer` | authorised_officer | all of the above + approve/reject notices + see complainant details |
| `admin` | admin | users, audit trail, configuration editor (no case evidence) |

Then: sign in as `analyst` → **Load the demo dataset** (≈90 s: 73 fictional complaints,
20 websites captured from local replica sites with real Chromium screenshots).

### 5-minute demo path
The timed flow from import to draft notice, with the points that need explaining, is in [docs/DEMO.md](docs/DEMO.md). A longer tour:

1. **Patrol queue** – websites sorted by risk; open `citizen-refund-cell.in`.
2. **Evidence** tab – screenshot, SHA-256 hashes, redirect chain, page elements, and the *Checks made* table (it followed the fee page and decoded the QR payee).
3. **Risk profile** – every red flag with a written reason; dismiss one and watch the score recompute; "could not be assessed" is listed, not counted as clean.
4. **Verify & notice** – try drafting a notice (refused), record a decision, draft DOCX/PDF; sign in as `officer` → **Notices** → approve (the drafter cannot approve their own draft).
5. **Campaigns** – start with *Questions for you*: each answer shows what it would merge or split. Then QuickProfit rotated `.xyz → .top` with new UPI IDs: linked by identical Kit DNA + TLD look-alike. The loan and rental operations both advertised on `shared-info-portal.in`: the portal is flagged and the bridge between them is *held*, not merged. Click a dashed link to see why; mark the identifier *genuine* or *decoy* and watch campaigns recompute.
6. **Monitoring** – re-check sites; change alerts for IP, DNS, certificate, content, payment IDs, blacklist and availability.
7. **Records** – Section C consolidated records; export CSV/XLSX.

---

## Safety and legal guardrails
* **Read-only capture**: no clicks, no form submission, no credentials, no payments, no downloads, no CAPTCHA bypass. Bot walls, login walls, private/suspended profiles, geo-blocks, expired domains, DNS failures and timeouts are *recorded as failure reasons*.
* **Isolated**: each capture uses a fresh, disposable browser context. Every request and every redirect hop is checked against policy (the browser guard follows redirects itself because Chromium does not route redirect hops); only GET/HEAD leave the browser; WebSockets are closed; non-global addresses (private, loopback, link-local, CGNAT, metadata) are refused. Demo mode reaches only the exact replica origin.
* **Offline by default**: `network.allow_external_capture` and `network.allow_live_lookups` are `false`. The demo uses local replica sites (`capture_mode=demo_replica`) and fixture intelligence labelled *Sample data (offline demo)*.
* **Human in the loop**: AI output is decision support. A notice cannot be drafted until an officer accepts/modifies the classification, needs a second person with `approve_notice`, and is never sent by the system.
* **Integrity**: evidence files and the audit log are SHA-256 hash-chained; Administration → *Integrity checks* re-hashes everything, and the **Audit trail** page lists every entry. Paths are stored relative to `data/`, so the folder can be archived or moved.
* **Privacy**: complainant details are kept apart from suspect details, never used for linking, masked for roles without `view_complainant_pii`, and every evidence view is audited.
* The Section 79(3)(b) template text is a placeholder for the Legal Section (`config/notice_templates.yaml`). The Section 63(4) BSA certificate is not generated; the stored hashes and capture metadata are the inputs it needs.

## Going live
Edit `config/settings.yaml`: remove/disable `demo_hosts`, set `allow_live_lookups: true` (RDAP, DNS, ASN, TLS, threat feeds) and, only with legal authorisation and controlled egress, `allow_external_capture: true`. To use a local LLM, install [Ollama](https://ollama.com), `ollama pull llama3.1:8b`, set `llm.enabled: true`. See [docs/HANDOVER.md](docs/HANDOVER.md).

## Documentation
* [docs/HANDOVER.md](docs/HANDOVER.md) – for the next developer: layout, extension points, where model training plugs in
* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) – pipeline, modules, data model
* [docs/TRACEABILITY.md](docs/TRACEABILITY.md) – every requirement (a)–(p), C and D: working, partial or missing, with the test that proves it
* [docs/COMPARISON.md](docs/COMPARISON.md) – what we took from CYBERTRACE, PatrolLens and VAER, and what we fixed
* [docs/BENCHMARK.md](docs/BENCHMARK.md) – linking and extraction evaluation
* [docs/ABSTRACT.md](docs/ABSTRACT.md) – submission abstract (~415- and ~250-word versions)

## Tests
```
.venv\Scripts\python.exe -m pytest -q      # 256 tests: requirement items (a) to (p), risk score, notice text, capture faults, replica sites, local model type suggestions and injected text, training text and model scoring, detail ownership, live lookup failures, extraction, browser check, dataset collection, linking, officer questions, scoring, API gates, capture policy, config validation
.venv\Scripts\python.exe -m bench.evaluate # linking benchmark + ablations
.venv\Scripts\python.exe -m bench.questions # officer-question order: ranked vs. random
.venv\Scripts\python.exe -m bench.large_sets # linking up to 1,000 complaints
.venv\Scripts\python.exe -m bench.risk_pages # risk score on made-up fraud and honest pages
.venv\Scripts\python.exe -m bench.extraction # messy English / Tanglish / Tamil text
```
