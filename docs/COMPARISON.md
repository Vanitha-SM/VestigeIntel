# What we took from the three reference projects, and what we changed

| | CYBERTRACE (abulaasvh) | PatrolLens (Bharathpurvath) | VAER (shriram-s7) |
|---|---|---|---|
| Form | Next.js + FastAPI + Postgres + Docker, isolated Playwright scanner, 123 tests | FastAPI + SQLite + React, single machine | Clickable HTML prototype + abstract |
| Strongest ideas | 3-layer extraction with obfuscation; hash-chained evidence vault; supervisor-gated notices; honest hard-mode clustering evaluation | "Not evaluated is not clean"; score floors; follows the site's payment link; real RDAP/DNS/TLS; honest status table; synthetic replicas | Kit DNA fingerprints; UPI-QR payee "money trail"; Certificate Transparency early warning; "trace the operation, not the URL" |
| Weak spot we targeted | Connected-component clustering: hard mode precision 0.62, a shared helpline pulled 5 unrelated complaints into a campaign, a shared portal merged two operations, a wording-only rotation was split | Cross-case links are shared-indicator matches only; no campaign view | No working implementation; Kit DNA, QR and CT are described, not built |

## Combined into Vestige Intel
* From **CYBERTRACE**: de-obfuscating extraction with an LLM fallback (we added source grounding), SSRF checks on every hop, SHA-256 evidence chain + tamper verification, role-gated notices, and *the habit of publishing a hard benchmark*. We built a harder synthetic benchmark that contains exactly their failure modes (decoy contact, shared portal, rotation, shared CDN infrastructure).
* From **PatrolLens**: grouped weighted scoring where unassessed rules leave the denominator; decisive-signal floors (we exempt whitelisted and decoy-flagged domains); one-step same-site payment-page follow; single-machine Python/SQLite deployability; replica sites marked `demo_replica`.
* From **VAER**: Kit DNA (implemented as a text-free structural SimHash), passive UPI-QR decoding with payee-vs-brand checks, and the operation-centric view.

## What is new in Vestige Intel
1. **Linking that explains itself and resists decoys** — typed, specificity-weighted evidence; payment IDs never down-weighted; flagged-but-not-down-weighted decoys; corroboration rule that holds uncorroborated bridges for review; suspected/strong tiers; officer remove/confirm and decoy/genuine controls.
2. **No double counting**: hosting attributes reached through the same domain do not add independent evidence (this alone was producing false "strong" links in our first version).
3. **Bounded planner** that logs fixed vs. chosen steps (mobile profile for cloaking, payment page, QR, lookups) with reasons.
4. **Measured**: F1 0.906 vs 0.745 (identifier-only CC), 0.164 (any-shared-value CC) and 0.123 (infra-only); 1.6 misplaced complaints vs 18.8 / 120.2 / 75.8; ablations show what each part contributes.
5. **Ranked officer questions**: unsettled links become questions that preview what each answer would merge or split. None of the three projects describes this. In simulation it beats random order, but not a simple largest-group-first order ([BENCHMARK.md](BENCHMARK.md)).
6. **Hand-over ready**: config-only extension, relative evidence paths, training-data export for whoever adds models.

## What we did not take (yet)
* CT-log early warning (VAER) — needs a live CT feed; documented as next step.
* Docker/Postgres stack (CYBERTRACE) — deliberately simpler; schema is portable.
* Tamil UI (none of the three had it either).
