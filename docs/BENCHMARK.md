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
Measured on 26 December 2026, after the two linking limits below were changed.

| System | Prec | Rec | F1 | Mixed clusters | Misplaced | Splits |
|---|---:|---:|---:|---:|---:|---:|
| **Vestige (tiered, decoy-aware)** | **1.000** | 0.833 | **0.906** | 0.0 | **0.0** | 7.2 |
| Connected components, any shared value | 0.091 | 0.899 | 0.164 | 1.0 | 120.2 | 5.8 |
| Connected components, complaint identifiers only | 0.687 | 0.814 | 0.745 | 2.0 | 18.8 | 8.0 |
| Infrastructure-only (domain, IP, NS, certificate) | 0.079 | 0.288 | 0.123 | 1.0 | 75.8 | 52.4 |
| ablation: without decoy hold | 0.716 | 0.934 | 0.810 | 2.0 | 18.8 | 5.0 |
| ablation: without kit / method / look-alike | 1.000 | 0.522 | 0.686 | 0.0 | 0.0 | 13.4 |
| ablation: without specificity weighting | 1.000 | 0.833 | 0.906 | 0.0 | 0.0 | 7.2 |

Extraction on the same synthetic text: P 0.998, R 0.998 (UPI, phone/WhatsApp, domain, Telegram, bank account).
Linking time: ~0.25 s per 193 complaints. Capture on the demo replicas: ~4.6 s per website including Chromium screenshots and planner follow-ups.

## Reading the results
* The **decoy hold** is worth +0.28 precision: without it the decoy line and the shared portal merge operations (18.8 misplaced complaints).
* **Kit DNA, look-alike siblings and script similarity** are worth +0.31 recall: without them rotated waves split (13.4 splits).
* "Mixed clusters" is low for the baselines only because they collapse almost everything into one giant cluster; "misplaced" shows the real damage.
* **Specificity weighting** has no measurable effect here, because the generator's shared infrastructure is already neutralised by the "same-domain attributes are not independent evidence" rule and its helplines are not phone-shaped. It matters on real data with CDN-hosted unrelated sites reached through different domains; we did not tune the generator to show it.
* Remaining recall loss: complaints that report **no identifier at all**, and an operation whose two scripts make its Telegram handle look like a shared contact (held for review by design: one officer click on *Genuine* releases it).

## Larger files
`python -m bench.large_sets`: the sets above joined into one file. Each keeps its own operations, websites and scripts, and all share one innocent
helpline and one classifieds site. Seeds 700-704.

| Complaints | Before: precision / recall / F1 | Now: precision / recall / F1 | Misplaced now |
|---:|---:|---:|---:|
| 193 | 1.000 / 0.951 / 0.975 | 1.000 / 0.951 / 0.975 | 0 |
| 386 | 0.876 / 0.904 / 0.890 | 1.000 / 0.835 / 0.910 | 0 |
| 579 | 0.374 / 0.897 / 0.528 | 1.000 / 0.843 / 0.915 | 0 |
| 1,000 | 0.246 / 0.906 / 0.387 | 1.000 / 0.847 / 0.917 | 0 |

An outside review questioned the linking at scale, and this showed why. Two things went wrong as files grew:
* **A shared contact stopped being recognised.** With enough complaints, every story is connected to every other through some in-between one. An identifier
  is now also flagged when at least 12 complaints share it and 65% of their pairs tell clearly different stories.
* **Loosely similar wording released it.** Two complaints that share a flagged contact joined when their wording was 0.5 alike, which happens by chance
  in a large file. The bar is now 0.8.

Both limits were chosen on other generated sets (seeds 800 and above). Seeds 700-704 had shown the fault but were not used to choose the limits; they
were then run once. At about 1,900 complaints, on five development files, precision rose from 0.162 to a mean of 0.985 (lowest 0.960) and recall fell from 0.877 to 0.814.
**The cost:** a few true links now wait for an officer, so recall is lower wherever it is measured below. This is generated text: phrases repeat
more, and more neatly, than in real complaints. Do not present these figures as accuracy on real files.

## Officer questions
`python -m bench.questions` simulates an officer who answers from ground truth and is always right. Results are means over 20
held-out datasets (seeds 500-519, 11.7 open questions each), run again once after the change above. The ordering was set on seeds 7, 11, 23, 42, 99.

| After N answers | Metric | Ranked | Largest first | Random |
|---|---|---:|---:|---:|
| 0 | F1 | 0.909 | 0.909 | 0.909 |
| | Recall | 0.837 | 0.837 | 0.837 |
| 1 | F1 | 0.930 | 0.926 | 0.913 |
| | Recall | 0.873 | 0.865 | 0.843 |
| 5 | F1 | 0.951 | 0.947 | 0.929 |
| | Recall | 0.910 | 0.902 | 0.870 |
| 10 | F1 | **0.959** | 0.955 | 0.946 |
| | Recall | **0.924** | 0.917 | 0.902 |

* No group mixed operations in these datasets, at any point. Before the change there were 1.25 mixed groups per dataset, and F1 was 0.922 before
  any answer and 0.971 after ten. So the starting point is safer and the F1 is about 0.01 lower.
* "Not the same" about a shared phone or website has two buttons: **shared** (it cannot link alone but still supports other evidence) and
  **excluded** (ignored everywhere). They now give the same figures here; before the change, exclusion was what removed the mixed groups.
* The first ranked answer lowers F1 on 0 of 20 datasets.
* Ranked order and largest-group-first are practically tied. Both beat random order. Do not claim a ranking advantage.
* **For payment IDs "not the same" means excluded, and that path is untested here:** the generator never shares a payment ID between
  different operations, so the simulated officer never answers "not the same" for one.
* Questions about names and codes shared by two groups matter most for the gain. Our generator gives operations such names and writes
  them in capitals; how often real complaints do is unknown.
* A real officer will sometimes answer wrongly or not know. That is not simulated.
* Earlier versions used seeds 300-319 and 400-419 once each.

## External check: CYBERTRACE hard mode
We ran our linker on the 100-complaint "hard mode" file that a rival project publishes with ground truth. The file is not
redistributed here. These figures predate the changes to the linking limits and were not measured again. Complaint text only, no website captures. We looked at these results during development, so this is not a blind test.

| System | Precision | Recall | F1 |
|---|---:|---:|---:|
| Their published result (reproduced by our identifier-only baseline) | 0.623 | 0.854 | 0.720 |
| **Vestige** | 0.869 | 0.854 | **0.861** |
| Vestige without kit / wording / look-alike evidence | 0.954 | 0.854 | 0.901 |

On that file the wording and look-alike evidence hurts: it joins ten noise complaints with identical text and numbered domains.

## If an officer must confirm whose a detail is

`python -m bench.ownership`: the same five generated sets of about 193 complaints. The simulated officer never makes a mistake and takes the
values named in most complaints first. One decision covers one value in all complaints that name it.

| Setting | Decisions made | Precision | Recall | F1 | Complaints in campaigns |
|---|---:|---:|---:|---:|---:|
| `none` | 0 | 1.000 | 0.833 | 0.906 | 127 |
| `people` (default since 25 December 2026), before any review | 0 | 1.000 | 0.306 | 0.467 | 79 |
| `people`, a quarter reviewed | 15 | 1.000 | 0.595 | 0.745 | 107 |
| `people`, half reviewed | 30 | 1.000 | 0.725 | 0.838 | 117 |
| `people`, all reviewed | 60 | 1.000 | 0.833 | 0.906 | 127 |
| `all`, before any review | 0 | 0.000 | 0.000 | 0.000 | 0 |
| `all`, half reviewed | 39 | 1.000 | 0.552 | 0.709 | 109 |
| `all`, all reviewed | 78 | 1.000 | 0.833 | 0.906 | 127 |

The other benchmark sections score the linking method itself, as if every detail had been confirmed. With the default setting, a new
installation starts at the "before any review" row and reaches those figures as officers confirm shared details.

`people` covers phones, payment IDs, accounts, e-mails and handles; website domains still link without confirmation. `all` includes domains.
Confirmation doesn't improve linking here, because the generated text rarely confuses the rules. Its value is safety on real text, which this
benchmark can't measure. A real officer will also make mistakes, which it doesn't model.

## Several pages for each website
`python -m bench.site_pages`. Until 26 December 2026 linking kept only the last captured page's fingerprint for each domain. Now every page counts,
two websites count as one piece of evidence however many pages match, and block, error and parking pages are left out. The sections above give each
site one fingerprint, so that change did not move their figures. This one gives each captured site a home page, an inner page or both, in random order.

| Case (mean of 5 seeds) | Pages used | Precision | Recall | F1 | Misplaced | Strong links |
|---|---|---:|---:|---:|---:|---:|
| Sites use only their own pages | last only (before) | 1.000 | 0.727 | 0.840 | 0.0 | 172.6 |
| | **every page (now)** | 1.000 | 0.805 | **0.890** | 0.0 | 219.2 |
| 20% of all sites share one ready-made page | last only | 1.000 | 0.698 | 0.821 | 0.2 | 165.6 |
| | **every page (now)** | 1.000 | 0.800 | **0.887** | 0.0 | 201.0 |

* The last two rows include the shared-page hold described next. Before the hold, and before the linking limits changed, they were
  0.861 / 0.760 / 0.800 (last page only) and 0.521 / 0.832 / 0.637 (every page).
* The 20% is an assumption, not a measured share. Real sites were not tested.

### Holding links that rest only on a widely shared page
`python -m bench.shared_pages`. In the app since 26 December 2026 (`decoy.hold_shared_pages`), exactly as measured: the rule, data and measures were
committed before the first run and not changed afterwards. The figures below were measured before the linking limits changed on 26 December 2026
("Larger files"); the script keeps those earlier limits so that they can be reproduced.
20 new generated datasets (seeds 600-619), each with one added operation of 120 complaints over 8 differently named websites that
reuses its own page. The rule is the one already used for shared phones, with the same thresholds; the script describes it in full.

Large operation that tells one story (means):

| Sites with the shared page | Safeguard | Precision | Recall | F1 | False merges | Wrong links left active | Officer reviews | Large operation's own page flagged | Its true links held |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0% | without | 0.998 | 0.665 | 0.793 | 1.30 | 4 | 14.4 | - | 0 |
| 0% | with | 0.998 | 0.665 | 0.793 | 1.30 | 4 | 14.4 | 0 of 20 | 0 |
| 5% | without | 0.924 | 0.665 | 0.765 | 2.05 | 22 | 14.4 | - | 0 |
| 5% | with | 0.971 | 0.665 | 0.781 | 1.45 | 6 | 15.2 | 0 of 20 | 0 |
| 10% | without | 0.830 | 0.665 | 0.728 | 2.05 | 99 | 14.4 | - | 0 |
| 10% | with | 0.983 | 0.665 | 0.787 | 1.60 | 5 | 15.4 | 0 of 20 | 0 |
| 20% | without | 0.576 | 0.665 | 0.606 | 2.00 | 458 | 14.4 | - | 0 |
| 20% | with | 0.948 | 0.665 | 0.772 | 2.65 | 8 | 15.4 | 0 of 20 | 0 |
| 40% | without | 0.347 | 0.666 | 0.455 | 1.80 | 1780 | 14.3 | - | 0 |
| 40% | with | 0.887 | 0.664 | 0.749 | 4.40 | 15 | 15.3 | 0 of 20 | 0 |

Large operation that runs two kinds of scam (means):

| Sites with the shared page | Safeguard | Precision | Recall | F1 | False merges | Wrong links left active | Officer reviews | Large operation's own page flagged | Its true links held |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0% | without | 0.998 | 0.593 | 0.741 | 1.30 | 4 | 41.3 | - | 0 |
| 0% | with | 0.998 | 0.590 | 0.738 | 1.30 | 4 | 42.2 | 4 of 20 | 100 |
| 5% | without | 0.921 | 0.593 | 0.715 | 2.05 | 24 | 41.3 | - | 0 |
| 5% | with | 0.998 | 0.590 | 0.738 | 1.35 | 4 | 43.0 | 4 of 20 | 100 |
| 10% | without | 0.825 | 0.593 | 0.679 | 2.05 | 107 | 41.3 | - | 0 |
| 10% | with | 0.988 | 0.590 | 0.735 | 1.60 | 5 | 43.2 | 4 of 20 | 100 |
| 20% | without | 0.562 | 0.593 | 0.565 | 2.00 | 483 | 41.3 | - | 0 |
| 20% | with | 0.935 | 0.590 | 0.717 | 2.70 | 8 | 43.2 | 4 of 20 | 100 |
| 40% | without | 0.333 | 0.594 | 0.425 | 1.80 | 1780 | 41.2 | - | 0 |
| 40% | with | 0.781 | 0.589 | 0.663 | 4.65 | 17 | 43.0 | 4 of 20 | 111 |

* **It helps whenever unrelated sites share a page.** With 5% or more of sites sharing it, F1 was better in 146 of 160 comparisons and worse in 4,
  and the gain grows with the share. With no shared page it brings no benefit.
* **It can wrongly hold a real operation.** With one story it never flagged the operation's page. With two stories it did in 4 of 20 datasets, holding 358 to 757
  true links in each of them (the table shows the mean over all 20). The operation split into one or two more groups, and F1 fell by up to 0.018.
* **Releasing them takes several answers.** Slightly different versions of one page are asked about separately, so the four affected datasets had 4 to 6
  extra questions; the others had 0 to 2. With every page question answered correctly, all four operations returned to their earlier grouping. The
  simulated officer is never wrong.
* **It does not fix everything.** At 20% and 40% the count of false merges is higher with it (many small mixed groups instead of one huge one), and wrong
  links remain where unrelated complaints use similar wording.
* **Why recall is only about 0.665 in the one-story test with no shared pages.** The large operation holds 87% of all true pairs, so it decides the figure. Its 8 websites have
  unrelated names, phones and payment IDs, and only its page ties them together. Of the missed pairs:
  * about 63% join two groups of that operation that share nothing. In 99.5% of its missed pairs where both complaints name a detail, at least one belongs to
    a website that was not captured (15% of sites are left uncaptured on purpose), so its page could not be compared. With every site captured, recall is 0.882.
  * about 33% involve a complaint that names no phone, payment ID, account, handle or website at all.
  * the rest, about 5%, are links held for review or smaller operations' separate groups.
* **Officer review recovers little of it.** Answering every question correctly (10 on average) lifts recall from 0.665 to 0.692, 8% of the missed pairs, and precision stays
  at 0.998. The app has no evidence to build a question from for the rest. Capturing more of the reported websites would recover far more.
* Limits: generated complaints, one shared page design, and shares that are assumptions. Real sites were not tested.

## Extraction on messy text
`python -m bench.extraction` scores rules on **AI-generated** sentences (spaced digits, `name @ bank`, Tanglish, Tamil script).

| Set | English | Tanglish | Tamil script |
|---|---:|---:|---:|
| First 32 sentences, before the fixes (F1) | 0.67 | 0.86 | 0.70 |
| Same sentences after fixing the rules against them | 1.00 | 1.00 | 1.00 |
| **16 new sentences, rules not tuned on them** | **0.75** | **0.89** | **1.00** |

On 26 December 2026 the rules learned to read handles without `@`, a miss listed below. The last row then became 0.82 / 0.89 / 1.00, but it is no longer
fully untuned, so keep quoting the row as printed.

Quote only the last row, with its size: 10, 5 and 5 values. It is far too small for a general accuracy claim, especially for Tamil.
Known misses: digits spelled as words, `w w w . name . com`, and account numbers introduced only by "Beneficiary:".

### Untrained local model: qwen3:4b
`python -m bench.extraction --model qwen3:4b` (Ollama, 2.5 GB, Q4_K_M, thinking off, temperature 0, reply held to a fixed structure). Run
once on the 16 unseen sentences, after the prompt settings and format checks were settled on the first 32.

| System | English F1 | Tanglish F1 | Tamil F1 | Correct of 20 | Wrong values added |
|---|---:|---:|---:|---:|---:|
| **Rules alone** | 0.75 | **0.89** | **1.00** | 15 | **0** |
| Rules + qwen3:4b | **0.82** | 0.73 | 0.91 | 16 | 3 |
| qwen3:4b alone | 0.67 | 0.60 | 0.80 | 12 | 3 |

* **The untrained model does not help overall.** It finds one more value and adds three wrong ones, so it stays switched off.
* With 20 values the difference is a few answers. This is a reason to collect more text, not a verdict on the model.
* About 1 second per sentence on an RTX 5070 Laptop GPU (8 GB). With its thinking step on it gave no answer within 170 seconds.
* The model was not trained or fine-tuned. In Ollama, `qwen3:4b` is the "Thinking 2507" version of Qwen3 4B. Human-written text is being collected for a fairer test: see [dataset/README.md](../dataset/README.md).

## Caveats (please keep these when quoting numbers)
* The generator and the linker were written by the same team; the benchmark shows the mechanism works on the failure modes we know about, not real-world accuracy.
* Extraction F1 on generated text is near-perfect by construction. Measure it on an annotated sample of real NCRP narratives before quoting.
* Thresholds in `config/linking.yaml` were set once and then evaluated across five seeds; they were not grid-searched against these seeds. The question settings were chosen on these five seeds and tested on held-out seeds.

## Risk score on made-up pages
`python -m bench.risk_pages`: AI-written pages of invented sites, with typed-in domain facts. The settings were chosen on 13 "dev" pages, then fixed.
The "check" pages below were written afterwards and scored once. The old rules are the ones in use before 26 December 2026.

| 20 check pages | Critical | High | Medium | Low |
|---|---:|---:|---:|---:|
| 10 fraud pages, old rules | 0 | 0 | 0 | 10 |
| 10 fraud pages, now | 2 | 4 | 3 | 1 |
| 10 honest pages, old rules | 0 | 1 | 0 | 9 |
| 10 honest pages, now | 0 | 1 | 3 | 6 |

* The old score averaged the areas, so everything a page did not do pulled it down, and only fixed minimums could make a site High.
* **Still missed:** a share-trading page that only shows a bank account (Low), and a card-stealing courier page, a loan page in Tamil and a page with only a QR picture (Medium). The phrase rules know little Tamil.
* **Wrongly raised:** a two-month-old honest shop with a sign-in box (High); a news story naming a bank, a crypto news blog and an old classifieds site named in five complaints (Medium).
* One more page, never captured, was 0% Low before and is "Not assessed" now.
* Same author for both sets and only 20 pages, so this shows the rules behave sensibly; it is not an accuracy figure for real sites.
