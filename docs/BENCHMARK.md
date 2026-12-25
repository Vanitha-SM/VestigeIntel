# Benchmark

`python -m bench.evaluate` → console table + `bench/results.json`. Runs in about a minute.

## Data
`vestige/synth.py` generates ~193 complaints per seed (seeds 7, 11, 23, 42, 99):
* 9 operations (investment ×2, task ×2, loan, rental, courier, KYC phishing, fake shop), 1–3 **waves** each. A new wave rotates the domain (often a TLD or spelling variant), UPI IDs, phone, Telegram handle and bank account, but keeps the **site kit** (small bit-noise in its fingerprint) and the **script** victims echo.
* Victims report only part of what they saw, often obfuscated (`hxxps://x[.]xyz`, spaced phone numbers, Tanglish sentences), sometimes include their own number.
* **Decoys**: a legitimate business line mentioned by 7 unrelated victims *and* by some victims of one operation; a classifieds portal referenced by both the loan and the rental operation (the CYBERTRACE hard-mode failures).
* **Shared infrastructure**: most sites sit behind 5 CDN IPs and one CDN nameserver pair.
* **Mule account**: one task operation also runs an "investment" script and collects through a shared mule UPI; it must stay one campaign.
* 60 unrelated noise complaints. 85% of sites are "captured" (hosting attributes + Kit DNA available).

Ground truth is read **only** by `bench/evaluate.py`; the linker sees what the pipeline would see (extractor output + site attributes).

## Metrics
Pairwise precision/recall/F1 over "same campaign" pairs (noise complaints are their own singleton groups);
**mixed clusters** = predicted clusters containing more than one true group; **misplaced** = complaints in a
multi-complaint cluster dominated by a different true group; **splits** = extra clusters an operation was broken into.

## Results (mean of 5 seeds)

| System | Prec | Rec | F1 | Mixed clusters | Misplaced | Splits |
|---|---:|---:|---:|---:|---:|---:|
| **Vestige (tiered, decoy-aware)** | **0.993** | 0.838 | **0.906** | 1.6 | **1.6** | 6.8 |
| Connected components, any shared value | 0.091 | 0.899 | 0.164 | 1.0 | 120.2 | 5.8 |
| Connected components, complaint identifiers only | 0.687 | 0.814 | 0.745 | 2.0 | 18.8 | 8.0 |
| Infrastructure-only (domain, IP, NS, certificate) | 0.079 | 0.288 | 0.123 | 1.0 | 75.8 | 52.4 |
| ablation: without decoy hold | 0.716 | 0.934 | 0.810 | 2.0 | 18.8 | 5.0 |
| ablation: without kit / method / look-alike | 0.992 | 0.616 | 0.754 | 1.6 | 1.6 | 11.6 |
| ablation: without specificity weighting | 0.992 | 0.838 | 0.906 | 2.0 | 2.2 | 6.8 |

Extraction on the same synthetic text: P 0.998, R 0.998 (UPI, phone/WhatsApp, domain, Telegram, bank account).
Linking time: ~0.25 s per 193 complaints. Capture on the demo replicas: ~4.6 s per website including Chromium screenshots and planner follow-ups.

## Reading the results
* The **decoy hold** is worth +0.28 precision: without it the decoy line and the shared portal merge operations (18.8 misplaced complaints).
* **Kit DNA, look-alike siblings and script similarity** are worth +0.22 recall: without them rotated waves split (11.6 splits).
* "Mixed clusters" is low for the baselines only because they collapse almost everything into one giant cluster; "misplaced" shows the real damage.
* **Specificity weighting** has almost no effect here, because the generator's shared infrastructure is already neutralised by the "same-domain attributes are not independent evidence" rule and its helplines are not phone-shaped. It matters on real data with CDN-hosted unrelated sites reached through different domains; we did not tune the generator to show it.
* Remaining recall loss: complaints that report **no identifier at all**, and an operation whose two scripts make its Telegram handle look like a shared contact (held for review by design: one officer click on *Genuine* releases it).

## Caveats (please keep these when quoting numbers)
* The generator and the linker were written by the same team; the benchmark shows the mechanism works on the failure modes we know about, not real-world accuracy.
* Extraction F1 on generated text is near-perfect by construction. Measure it on an annotated sample of real NCRP narratives before quoting.
* Thresholds in `config/linking.yaml` were set once and then evaluated across five seeds; they were not grid-searched against these seeds.
