# Requirement check

Each item of the requirement document, checked against the code on 25 December 2026.
**Working** = runs on the demo data and a test proves it. **Partial** = works with the limit stated. **Missing** = not built.
Tests named `test_a_…` to `test_p_…` are in `tests/test_requirements.py`, which imports the sample file and runs the whole flow once.
The demo uses local replica sites and labelled sample domain records. Live capture is switched off and was not tested. Live lookups are switched off in the app and were tried only as item (e) says.

| Item | Status | Proof | Limits |
|---|---|---|---|
| (a) Read the daily complaint file | Working | `test_a_…`; `ingest.py` | Tested with sample files only, not a real NCRP export |
| (b) Find URLs, profiles, phones, emails, payment IDs | Partial | `test_b_…`, `tests/test_extract.py` | A page named only in words ("facebook page Chennai Deals") is not found. An Instagram post link does not reveal the account |
| (c) Repeats, look-alikes, six domain statuses | Working | `test_c_…`; `register.py`, `lookalike.py` | |
| (d) Controlled capture, hashes, redirects, failure reasons | Partial | `test_d_…`, `tests/test_browser_status.py`; `capture.py` | Demo replicas only. Telegram, Instagram and Facebook pages are opened like any page; platforms often demand a login, which is recorded as the failure reason. The app never logs in |
| (e) Domain and hosting details | Partial | `test_e_f_…`; `domain_intel.py` | Demo uses sample records. Live RDAP, DNS and TLS lookups were tried on eight well-known legitimate domains on 25 December 2026 (`tools/check_lookups.py`): all 13 fields came back for seven; for example.com the computer's DNS server gave no answer. Not tried on suspect sites, and off by default. Past addresses come only from the app's own checks, not a historical DNS service |
| (f) Blacklist match with source, date, reason, confidence | Working | `test_e_f_…`; `register.blacklist_status` | Uses lists the unit imports; a match is an indicator, not a verdict |
| (g) Payment modes and 16 red flags | Working | `test_g_h_…`; `payments.py`, `config/payment_flags.yaml` | Read from the page only; the app never pays or submits anything |
| (h) Payment table, weighted risk, human verification | Working | `test_g_h_…` | |
| (i) Website risk profile | Working | `test_i_…`; `config/scoring.yaml` | Rules about changes need at least two checks of a site |
| (j) Flag count, applicable criteria, percentage, level, reasons | Working | `test_i_j_…` | |
| (k) Website type and fraud type | Partial | `test_k_…`; `risk.recommend_type` | Keyword and evidence rules. Accuracy on real complaints has not been measured |
| (l) Officer accepts, rejects or changes the result | Working | `test_l_n_o_…`, `tests/test_api.py` | |
| (m) Related domains and infrastructure clusters | Partial | `test_m_…`; `pipeline.infrastructure_clusters` | Registrant matches depend on what registration records show, and most are private |
| (n) Evidence record | Working | `test_d_…`, `test_l_n_o_…` | |
| (o) Draft Section 79(3)(b) notice, DOCX and PDF | Working | `test_l_n_o_…`, `test_o_…` | States only the type, flags and payment IDs an officer confirmed, plus the page address, complaint numbers and capture record; hosting and registrar lookups stay in the app. A second officer approves; the app never sends it. Wording needs legal review |
| (p) Monitoring and alerts | Working | `test_p_…`; `monitor.py` | Automatic checks are off until `monitoring.interval_minutes` is set. The demo change is a labelled button |
| Consolidated record (section C) | Working | `test_consolidated_record_…` | Suggested and verified types are separate columns |

## Key conditions

| Condition | Status | Proof |
|---|---|---|
| Runs locally | Working | Demo needs no internet; `settings.yaml` keeps live capture off |
| Local language model | Working for type suggestions only | `llm.types_for` suggests a fraud and website type beside the rules' answer; an officer confirms one, and the rules carry on alone if it fails (`tests/test_type_suggestions.py`). Measured on AI-generated test data only. Suspect or victim stays with the rules; see `MODEL_TEST_PLAN.md` |
| Reasons shown for every score and suggestion | Working | `test_i_j_…`, `test_k_…` |
| Evidence integrity and role-based access | Working | `tests/test_api.py`, `tests/test_guards.py` |
| Rules, weights and categories changed without code | Working | `config/*.yaml`, `tests/test_guards.py` |
| Officer decides before any notice | Working; the notice leaves out the automated risk score, campaign links and every unconfirmed suggestion | `tests/test_api.py`, `test_l_n_o_…`, `tests/test_type_suggestions.py` |
| Officer confirms whose a detail is before it links or is noticed | Working, on by default for phones, payment IDs, accounts, e-mails and handles; website domains link without it | `tests/test_ownership.py`; `ownership.confirmation` in `settings.yaml`; effect on linking in `BENCHMARK.md` |

## Beyond the requirement

* Complaint links that explain their evidence, with officer questions and a preview of what each answer would merge or split.
* Page-layout fingerprints that follow an operation across changed domains.
* Export of officer decisions for later model work (`tools/export_training_data.py`).
