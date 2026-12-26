# Requirement check

Each item of the requirement document, checked against the code on 25 December 2026 and corrected on 26 December 2026 after an outside review.
The review's faults were reproduced before this table was changed.
**Working** = runs on the demo data and a test proves it. **Partial** = works with the limit stated. **Missing** = not built.
Tests named `test_a_…` to `test_p_…` are in `tests/test_requirements.py`, which imports the sample file and runs the whole flow once.
The demo uses local replica sites and labelled sample domain records. Live capture is switched off and was not tested. Live lookups are switched off in the app and were tried only as item (e) says.

| Item | Status | Proof | Limits |
|---|---|---|---|
| (a) Read the daily complaint file | Partial | `test_a_…`; `ingest.py` | Bank accounts and social handles typed in their own columns are stored but not used. A repeated acknowledgement number is skipped with a notice, so new suspect details on it are lost. Tested with sample files only, not a real NCRP export |
| (b) Find URLs, profiles, phones, emails, payment IDs | Partial | `test_b_…`, `tests/test_extract.py` | Misses handles written without @ and some newer domain endings, and can read a missing space after a full stop as a website. A page named only in words ("facebook page Chennai Deals") is not found. An Instagram post link does not reveal the account |
| (c) Repeats, look-alikes, six domain statuses | Partial | `test_c_…`; `register.py`, `lookalike.py` | Every site on a free host such as vercel.app counts as one domain. With 579 or more generated complaints an innocent shared helpline is no longer flagged, and separate operations merge |
| (d) Controlled capture, hashes, redirects, failure reasons | Partial | `test_d_…`, `tests/test_browser_status.py`; `capture.py` | A site with an untrusted certificate is recorded as unavailable with nothing saved, and a page saying "login to continue" is recorded as a failure. Demo replicas only. Telegram, Instagram and Facebook pages are opened like any page; platforms often demand a login, which is recorded as the failure reason. The app never logs in |
| (e) Domain and hosting details | Partial | `test_e_f_…`; `domain_intel.py` | Demo uses sample records. Live RDAP, DNS and TLS lookups were tried on eight well-known legitimate domains on 25 December 2026 (`tools/check_lookups.py`): all 13 fields came back for seven; for example.com the computer's DNS server gave no answer. Not tried on suspect sites, and off by default. Past addresses come only from the app's own checks, not a historical DNS service |
| (f) Blacklist match with source, date, reason, confidence | Partial | `test_e_f_…`; `register.blacklist_status` | Listing one site on a free host marks every site there. Uses lists the unit imports; a match is an indicator, not a verdict |
| (g) Payment modes and 16 red flags | Partial | `test_g_h_…`; `payments.py`, `config/payment_flags.yaml` | "Unauthorised gateway" only sees card fields typed on the site itself, and some payment words match inside other words. Read from the page only; the app never pays or submits anything |
| (h) Payment table, weighted risk, human verification | Partial | `test_g_h_…` | The gateway indicator says "Requires Verification" or "No", never "Yes", because the app cannot establish authorisation. The highest demo score is 35.6% |
| (i) Website risk profile | Working | `test_i_…`; `config/scoring.yaml` | Rules about changes need at least two checks of a site |
| (j) Flag count, applicable criteria, percentage, level, reasons | Partial | `test_i_j_…` | Every High and Critical score in the demo comes from a fixed minimum; the weighted score alone reaches 50.7% at most. A site that was never captured is shown as 0%, Low |
| (k) Website type and fraud type | Partial | `test_k_…`; `risk.recommend_type` | Keyword and evidence rules. Accuracy on real complaints has not been measured |
| (l) Officer accepts, rejects or changes the result | Working | `test_l_n_o_…`, `tests/test_api.py` | |
| (m) Related domains and infrastructure clusters | Partial | `test_m_…`; `pipeline.infrastructure_clusters` | Registrant matches depend on what registration records show, and most are private |
| (n) Evidence record | Working | `test_d_…`, `test_l_n_o_…` | |
| (o) Draft Section 79(3)(b) notice, DOCX and PDF | Partial | `test_l_n_o_…`, `test_o_…` | Every website type gets the same justification text, and Tamil prints as boxes in the PDF. States only the type, flags and payment IDs an officer confirmed, plus the page address, complaint numbers and capture record; hosting and registrar lookups stay in the app. A second officer approves; the app never sends it. Wording needs legal review |
| (p) Monitoring and alerts | Partial | `test_p_…`; `monitor.py` | Any change in page text raises an alert. Automatic checks are off until `monitoring.interval_minutes` is set. The demo change is a labelled button |
| Consolidated record (section C) | Working | `test_consolidated_record_…` | Suggested and verified types are separate columns |

## Key conditions

| Condition | Status | Proof |
|---|---|---|
| Runs locally | Working | Demo needs no internet; `settings.yaml` keeps live capture off |
| Local language model | Working for type suggestions only | `llm.types_for` suggests a fraud and website type beside the rules' answer; an officer confirms one, and the rules carry on alone if it fails (`tests/test_type_suggestions.py`). Measured on AI-generated test data only. Suspect or victim stays with the rules; see `MODEL_TEST_PLAN.md` |
| Reasons shown for every score and suggestion | Working | `test_i_j_…`, `test_k_…` |
| Evidence integrity and role-based access | Working, with limits: the hash chain has no key, so someone who can write to the database could rebuild it, and repeated wrong passwords do not lock an account | `tests/test_api.py`, `tests/test_guards.py` |
| Rules, weights and categories changed without code | Working | `config/*.yaml`, `tests/test_guards.py` |
| Officer decides before any notice | Working; the notice leaves out the automated risk score, campaign links and every unconfirmed suggestion | `tests/test_api.py`, `test_l_n_o_…`, `tests/test_type_suggestions.py` |
| Officer confirms whose a detail is before it links or is noticed | Working, on by default for phones, payment IDs, accounts, e-mails and handles; website domains link without it | `tests/test_ownership.py`; `ownership.confirmation` in `settings.yaml`; effect on linking in `BENCHMARK.md` |

## Beyond the requirement

* Complaint links that explain their evidence, with officer questions and a preview of what each answer would merge or split.
* Page-layout fingerprints that follow an operation across changed domains.
* Export of officer decisions for later model work (`tools/export_training_data.py`).
