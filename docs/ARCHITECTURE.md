# Architecture

```mermaid
flowchart LR
  A[Daily NCRP XLSX/CSV] --> B[ingest.py<br/>header detection, aliases]
  B --> C[extract.py<br/>patterns + context NLP<br/>+ optional LLM, grounded]
  C -->|URLs| D[planner.py<br/>primary capture + chosen follow-ups]
  D --> E[capture.py<br/>SSRF-guarded fetch, Chromium screenshot,<br/>failure reasons, QR decode]
  D --> F[domain_intel.py<br/>RDAP DNS ASN TLS / fixtures]
  E --> G[page.py + kitdna.py<br/>elements, claims, Kit DNA]
  G --> H[payments.py<br/>modes + 16 flags]
  F --> I[risk.py + rules.py<br/>facts -> configurable rules -> score]
  H --> I
  R[(register.py<br/>register, blacklists, look-alikes)] --> I
  C --> L[linking.py<br/>typed, tiered, decoy-aware links]
  F --> L
  G --> L
  L --> M[Campaigns + pending bridges]
  I --> N[Officer review<br/>accept / reject / modify / flags]
  M --> N
  N --> O[notices.py<br/>DOCX/PDF draft -> authorised officer]
  N --> P[export.py<br/>Section C CSV/XLSX]
  D --> Q[monitor.py<br/>re-capture, change alerts]
  E & O --> V[(audit.py<br/>hash-chained evidence + audit)]
```

## Processing a batch (`pipeline.full_run`)
1. **Extract** each complaint: narrative + suspect fields; complainant fields are extracted only to *recognise and exclude* the complainant's own values. Each indicator keeps its source span, role, method and confidence.
2. **Websites**: every suspect URL (not platform/gateway URLs) becomes a website record, linked to its complaints.
3. **Capture** each new website through the planner (primary capture always; follow-ups chosen and logged). Evidence files are hashed into the evidence chain.
4. **Assess**: build facts → run `scoring.yaml` and `payment_flags.yaml` → classify → store an assessment (older ones kept, marked not current).
5. **Link** complaints into campaigns, then **re-assess** with the full picture (kit families, shared payment IDs, decoy flags), then link again.

## Linking algorithm (`linking.Linker.run`)
1. Inverted index of identifiers per complaint; site-derived attributes (IP, nameservers, certificate, Kit DNA) carry the domain they came from.
2. **Flag** identifiers seen in ≥3 complaints whose narratives fall into ≥2 clearly different groups (identifier-masked TF-IDF similarity + fraud category). Identifiers already too weak to link are not flagged.
3. **Evidence per pair**: shared identifiers (weight by type × specificity), Kit DNA exact/near across *different* domains, look-alike sibling domains, narrative-script similarity.
4. **Score** = noisy-OR of weights; **tier**: suspected (one strong identifier) / strong (≥2 independent kinds) / weak.
5. **Corroboration**: links resting only on flagged (non-payment) identifiers merge only if the two complaints are already in the same component via other links or share the same script; otherwise **held**. Links resting only on similar wording are held too, except that a lone complaint may join one established campaign when it matches several of its members.
6. Officer overrides (remove/confirm link; genuine, shared or decoy identifier) are applied; **campaigns** = connected components over active suspected/strong links. Each campaign reports key identifiers, rotated identifiers, evidence kinds, confidence and pending bridges.

## Risk scoring (`risk.score`)
* Rules are grouped into domain, content, payment and intelligence. An area is as strong as the weight of its red flags (`full` = the weight at which it counts completely), and `most` is the highest share of the score it can give alone. Areas add up: score = 1 − (1 − content)(1 − domain)(1 − payment)(1 − intelligence). An area with nothing in it never lowers the score.
* The **red-flag percentage** (weight found / weight that applies) is shown separately and does not set the level.
* **Not assessed**: a site whose page was never read cannot be called Low. If a later check meets a block, error or parking page, the score keeps using the last saved copy of the real page and says so.
* Rules whose facts are unknown are **not assessed** (excluded from the denominator and listed).
* **Floors** lift the score for decisive signals (blacklist, prior action, look-alike credential page, repeated payment ID, named in ≥3 complaints with a sign of fraud on the site; complaints alone give Medium) except for whitelisted domains and shared/decoy-flagged domains.
* Officer-dismissed flags are removed from the score and listed separately.

## Data model (SQLite, `db.py`)
`complaints`, `indicators` (with spans/roles), `websites`, `website_complaints`, `captures` (one row per capture/profile, planner log, elements, Kit DNA, payment), `domain_intel` + `intel_history`, `register`, `blacklist`, `feeds`, `assessments` (facts, risk, payment, classification), `reviews` (website and flag decisions), `link_overrides`, `identifier_overrides`, `evidence` (hash chain), `audit` (hash chain), `notices`, `alerts`, `users`, `sessions`, `kv` (latest linking result, job summaries).

## Security model
* Roles and permissions in `settings.yaml`; every route checks a permission.
* Captured page content is hostile input: the UI escapes every string; captured HTML is served only as plain text.
* Sessions: random tokens, HttpOnly + SameSite=Strict cookies, 8-hour expiry; passwords PBKDF2-SHA256 (240k iterations).

## Officer questions
`questions.py` turns unsettled links into questions (shared identifier, distinctive shared word, similar wording). It tries every answer through `Linker.decide`, the same step the real recalculation uses, and orders questions by expected number of complaint pairs joined or split. For a shared phone or website, "not the same" stores a *shared* decision (it never links alone but still supports other evidence); the separate *decoy* button removes it as evidence everywhere. Payment IDs have only genuine and decoy. Answers are stored as ordinary link/identifier overrides and audited, so they can be reviewed and undone.
