# Test plan: qwen3:4b for fraud types and for whose detail is whose

Status, 25 December 2026: **the scorer is built, and untrained qwen3:4b does not pass on AI-generated text.** No human-written rows exist yet.
Extraction stays on rules (see [BENCHMARK.md](BENCHMARK.md)). The model stays off unless it passes the limits below, and even then it only
suggests: officers decide.

## First result: AI-generated development text
432 complaints from 117 story templates (`python -m bench.suggestions --model qwen3:4b`; see [training/README.md](../training/README.md)).
Half use ordinary wording, half are unusual scenarios that avoid the obvious words. This is not evidence about real complaints.

| | Rules | Untrained qwen3:4b |
|---|---:|---:|
| Fraud type right | 51% | 55% |
| - ordinary wording | **93%** | 78% |
| - unusual wording | 17% | 37% |
| Website type right (when a page was captured) | **33%** | 21% |
| Victim's details treated as the suspect's | 366 of 546 | 141 of 546 |
| Suspect's details marked as the victim's | **0 of 560** | 241 of 560 |
| Failed replies | 0 | 0 |
| Typical time per complaint | about 0.01 s | 1.2 s |

The fraud-type difference is too small to call: +4 points, 95% interval -4 to +13. The model fixed 66 of the rules' answers and broke 48.
It would also hide 43% of suspect details, so it fails all three tests. The rules were improved on the training text before this run.

## The two questions
1. **Type suggestions.** Given a complaint, and the captured page when there is one, which fraud type and website type should be suggested?
2. **Suspect or victim.** Given a complaint and the values the rules already found in it, does each value belong to the suspect or the
   victim? The model never adds values here.

## Baseline to beat
| Test | Simple baseline | What we know today |
|---|---|---|
| Fraud type (12 types) | Keyword rules in `config/categories.yaml` | 175 of 193 right on one generated dataset. Not a fair score: that text uses the same phrases as the keyword list |
| Website type (21 types) | The same rules plus page signals (`risk.recommend_type`) | See the first result above |
| Suspect or victim | Cue-word rules ("my number", "ennoda") in `extract.py` | On our 48 AI-generated sentences: 1 of 11 victim details missed, 0 of 46 suspect details wrongly marked as the victim's |

Also report the trivial answers ("always the most common type", "everything is the suspect's"), so a high score on lopsided data doesn't mislead.
Rules may be improved on the development rows first, so the model faces the best simple version.

## Test data needed
Existing generated and AI-written text can check that the test runs. It can't decide the result.

| Data | Have | Need |
|---|---|---|
| Complaints written by people | 0 returned; 6 workbooks of 30 rows ready | 180 rows for a first look (about 60 locked for testing); about 15 writers for a firm answer |
| Whose detail each value is | The workbooks already ask for it | At least 50 victim details in the test portion. The instructions ask for one in at least 27 of each writer's 30 complaints |
| Fraud type of each complaint | In the workbooks: writers choose from the 12 types, and from the 21 website types when there is a website | Nothing more |
| Page texts for website types | 13 demo replica addresses, all written by us | A first look: 60 invented page texts, 10 types x 6, by people who haven't seen the keyword list |

**The writers pick the types themselves**, so nobody has to read the test rows to label them. The columns come last, and the instructions say to
write the story first, so the type names don't shape the wording. The 21 website types are the list in the requirement; it gives no list of
fraud types, so those 12 are ours.

How big a difference each test size can show (paired comparison, 80% power, 5% level; rough, because one writer's rows resemble each other):

| Test rows | Smallest real gain we could expect to notice |
|---:|---|
| 60 (6 writers) | about 20 points |
| 150 (15 writers) | about 10 points |

So six writers can reveal a large gain or a clear failure, not a small gain. Website types would be a first look only.

## Method
1. Build the scorer and check it on AI-generated text.
2. Improve the rules and settle one prompt on **human-dev only**. Try three set-ups there and pick one: model alone, model only when no keyword
   matches (types), model only when the rules find no cue (roles).
3. Commit, then run **human-test once**, rules and the chosen set-up on the same rows. The tool shows totals only and logs the run.
4. Report by language with the number of rows, failed replies counted as wrong. Publish the result whichever way it goes.

**Human-test rows are never used for tuning**: nobody reads their text or mistakes to change rules, keywords, prompts or limits. If something is
changed after the test run, new test writers are needed for a new claim.

## When the model would be switched on
Fixed now, before any data exists. Each test is decided separately; all points must hold.

* **Types:** at least 10 points more accurate than the rules, with a 95% interval for the difference above zero; no language more than 5 points worse.
* **Roles:** at least a third fewer victim details treated as the suspect's, **and** no more suspect details marked as the victim's than the rules.
  The first error exposes a victim to being linked as a suspect; the second hides evidence.
* **Both:** at most 2% failed replies, and typically under 3 seconds per complaint on the project laptop.

If any point fails, the rules stay. A result too small to call counts as a fail.

## Time
Model timings were measured on the RTX 5070 laptop with nine demo complaints per task; answers were not scored.

| Step | Time |
|---|---|
| Fraud-type column, scorer and tests | Under an hour of coding-agent work, plus your review |
| Writing 30 complaints | Roughly 2 hours per writer (our guess: 4 minutes each) |
| Writing 60 page texts | Roughly 10 hours in total, shared (our guess: 10 minutes each) |
| Model run, types | About 1 second per complaint after an 8-second start |
| Model run, roles | Usually under 1 second, but 3 to 14 seconds on four of nine. The reply length must be capped to the number of values |
| Full run on 180 complaints, both tests | About 6 to 15 minutes |

Waiting for the writers decides the calendar. If the workbooks return within a week, the first-look result is possible a day or two later, well before
the finale on 29 January 2027. It isn't needed for the abstract, which already calls the model "planned".
