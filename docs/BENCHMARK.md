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
| ablation: without specificity weighting | 0.993 | 0.838 | 0.906 | 1.6 | 1.6 | 6.8 |

Extraction on the same synthetic text: P 0.998, R 0.998 (UPI, phone/WhatsApp, domain, Telegram, bank account).
Linking time: ~0.25 s per 193 complaints. Capture on the demo replicas: ~4.6 s per website including Chromium screenshots and planner follow-ups.

## Reading the results
* The **decoy hold** is worth +0.28 precision: without it the decoy line and the shared portal merge operations (18.8 misplaced complaints).
* **Kit DNA, look-alike siblings and script similarity** are worth +0.22 recall: without them rotated waves split (11.6 splits).
* "Mixed clusters" is low for the baselines only because they collapse almost everything into one giant cluster; "misplaced" shows the real damage.
* **Specificity weighting** has no measurable effect here, because the generator's shared infrastructure is already neutralised by the "same-domain attributes are not independent evidence" rule and its helplines are not phone-shaped. It matters on real data with CDN-hosted unrelated sites reached through different domains; we did not tune the generator to show it.
* Remaining recall loss: complaints that report **no identifier at all**, and an operation whose two scripts make its Telegram handle look like a shared contact (held for review by design: one officer click on *Genuine* releases it).

## Officer questions: does the order matter?
`python -m bench.questions` simulates an officer who answers from ground truth and is always right. F1 after N answers,
20 held-out datasets (seeds 400-419, about 13 open questions each). The ordering was set on seeds 7, 11, 23, 42, 99.

| Order | 0 | 1 | 2 | 3 | 5 | 10 |
|---|---:|---:|---:|---:|---:|---:|
| **Ranked by expected effect** | 0.922 | 0.913 | 0.926 | 0.932 | **0.943** | **0.955** |
| Largest group first (simple rule) | 0.922 | 0.932 | 0.933 | 0.943 | 0.946 | 0.958 |
| Random (mean of 10 orders) | 0.922 | 0.924 | 0.925 | 0.927 | 0.929 | 0.939 |

* From the second answer on, the ranked order beats random order on average. After 3 answers it is ahead on 14 of 20 datasets and behind on 6.
* **The first ranked answer lowers F1 on average (0.922 to 0.913).** The likely cause is that answering "not the same" for a shared
  phone or portal removes it everywhere, including between complaints of the operation that really used it. Not yet investigated per dataset.
* **It does not beat the simple "largest group first" rule**, which is ahead at every step. What the ranking adds over
  that rule is the preview of each answer, not a better score.
* Questions about names and codes shared by two groups (a group name, code word or agent name) matter most for the gain. Our
  generator gives operations such names and writes them in capitals; how often real complaints do is unknown.
* An earlier version counted any rare word, not only names and codes. On its own held-out seeds (300-319) it scored 0.937 after five
  answers against 0.923 for random. It was replaced because it asked about ordinary words such as "sent" on the small demo dataset.
* A real officer will sometimes answer wrongly or not know. That is not simulated.

## External check: CYBERTRACE hard mode
We ran our linker on the 100-complaint "hard mode" file that a rival project publishes with ground truth. The file is not
redistributed here. Complaint text only, no website captures. We looked at these results during development, so this is not a blind test.

| System | Precision | Recall | F1 |
|---|---:|---:|---:|
| Their published result (reproduced by our identifier-only baseline) | 0.623 | 0.854 | 0.720 |
| **Vestige** | 0.869 | 0.854 | **0.861** |
| Vestige without kit / wording / look-alike evidence | 0.954 | 0.854 | 0.901 |

On that file the wording and look-alike evidence hurts: it joins ten noise complaints with identical text and numbered domains.

## Extraction on messy hand-written text
`python -m bench.extraction` scores rules on sentences we wrote by hand (spaced digits, `name @ bank`, Tanglish, Tamil script).

| Set | English | Tanglish | Tamil script |
|---|---:|---:|---:|
| First 32 sentences, before the fixes (F1) | 0.67 | 0.86 | 0.70 |
| Same sentences after fixing the rules against them | 1.00 | 1.00 | 1.00 |
| **16 new sentences, rules not tuned on them** | **0.75** | **0.89** | **1.00** |

Quote only the last row, with its size: 10, 5 and 5 values. It is far too small for a general accuracy claim, especially for Tamil.
Known misses: digits spelled as words, `w w w . name . com`, handles without `@`, and account numbers introduced only by "Beneficiary:".

### Untrained local model
`python -m bench.extraction --model <name>` adds an untrained local model to the rules and scores the same sentences. It never
downloads anything and stops with an error if the model is missing. **No model has been measured yet.**

## Caveats (please keep these when quoting numbers)
* The generator and the linker were written by the same team; the benchmark shows the mechanism works on the failure modes we know about, not real-world accuracy.
* Extraction F1 on generated text is near-perfect by construction. Measure it on an annotated sample of real NCRP narratives before quoting.
* Thresholds in `config/linking.yaml` were set once and then evaluated across five seeds; they were not grid-searched against these seeds. The question settings were chosen on these five seeds and tested on seeds 400-419.
