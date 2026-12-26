# Demo run

Everything on screen is invented: 73 complaints and the replica sites in `mock_sites/server.py`. Each replica shows a red DEMO REPLICA banner,
runs on this computer only, and cannot send or store what is typed. Domain information is labelled fixture data.

## Start it
The demo has its own data folder, so it never touches the normal application data:

```powershell
$env:VESTIGE_DATA_DIR = "data-demo"; python run.py
```

Sign-in details are in `data-demo/initial_credentials.txt`. An empty folder starts an empty demo; use *Load the demo dataset*.

## The flow, timed on 26 December 2026
One run from an empty database, clicked by a script on the project laptop. These are the app's times; talking and reading come on top.

| Step | Where | App time |
|---|---|---:|
| 1. Import 73 complaints, capture 21 web addresses, link | Overview, *Load the demo dataset* | 84 s |
| 2. Confirm whose the shared details are (19 then, 18 now) | Confirm details | 14 s (0.7 s each) |
| 3. See why complaints are linked | Campaigns, first campaign; the best-supported link is open, click any other | 1.5 s |
| 4. Confirm two red flags and one payment ID | The campaign's `quickprofit-trade.top`, Risk profile and Payment tabs | 4.4 s |
| 5. Confirm the type | Verify & notice | 2.1 s |
| 6. Draft the notice | Same tab | 1.5 s |
| **Total** | | **about 1 min 48 s** |

## Where it stalls or needs explaining
| Point | What to do or say |
|---|---|
| **Import takes 84 s**, about 3.3 s for each web address, each in a fresh browser | Import before the audience arrives, or talk over it |
| Import slows down when something else uses the graphics card | It took 160 s with a game running. Close games and video tools first |
| **18 details to confirm**, one by one | Confirm 3 or 4 aloud, for example `qpdesk77@ybl` (suspect's) and the courier helpline `9840090001` (neither, which asks once more because it cannot be changed on the same screen); do the rest beforehand |
| The helpline is suggested as the suspect's | A wrong suggestion, and a good example of why an officer decides |
| Campaigns already exist before any confirmation | Websites link without confirmation; phones, payment IDs and accounts do not |
| 86% of the links in the largest campaign are strong, but only 42% in the second | "Strong" needs two independent kinds of evidence. The rest are suspected links, which also join complaints. The app calls this share "confidence" in its data; it is not the chance that the campaign is real |
| Rules and model disagree on some sites | Show `cloak-rewards.click`: the officer must choose. Scores shown are from AI-generated test data only |
| The model calls the expired page "benign" | Only a type suggestion; risk and queue place do not change |
| Two shared portal addresses show "Rules only" | Unrelated complaints name the portal, so their text says nothing about it |
| The notice says "the authorised officer has recorded" | While it is a draft, the reviewing officer has recorded it and the authorised officer has not yet approved. It is marked as draft wording pending legal review |
| The notice needs a second person | Sign in as `officer` to approve; the drafter cannot |
| The channel is on "Tarang" | An invented platform at `tarang.example`, an address that can never be registered. The demo therefore shows no Telegram handle; reading them is covered by tests |
| Demo QR codes are readable | They must be, to show decoding. Ask people not to scan them; nobody has checked whether the invented UPI IDs exist |

## What changed when the replicas were restyled (26 December 2026)
Same complaints, before and after, with nothing tuned to the result. Real names were replaced by invented ones: Neithal Bank, Maruthanila State
Police, Zuvano.

* **Campaigns:** the same 8, with the same members. Restyling first dropped the QuickProfit campaign's strong links from 42 to 0, which exposed a fault:
  linking kept only the last page captured on each domain. It now keeps every page, and the 42 are back. After officers confirm details the
  campaign has 14 complaints and 73 strong links of 85. No other campaign changed with the fix. See "Several pages for each website" in BENCHMARK.md.
* **Risk levels:** none changed. The shared portal went from 5.5% to 4.8% (Low). The invented bank, police and shop no longer trigger the checks that protect
  real brands (look-alike domain and false identity), because invented brands are not on the protected list. The shop page also lost two page-content flags (C2, C10), and the QuickProfit deposit page gained one (C1).
* **Type suggestions:** the rules changed nowhere. The model changed on one site: the refund portal went from "Fake government website" to "Fake customer-care/support website", so it
  now differs from the rules.

## What changed with the fixes after the outside review (26 December 2026, later)
The settings were chosen on separate made-up pages, not on these replicas (see "Risk score on made-up pages" in BENCHMARK.md).

* **Risk levels:** Critical 6 → 13, High 10 → 3, Medium 0 → 1, Low 5 → 2, Not assessed 0 → 2. No site needs a fixed minimum to reach its level any more. The shared portal is still Low (26.4%).
* **Not assessed:** the expired domain and the site that was never captured used to show Low.
* **If you say one thing about the score:** each red flag adds to it, and nothing the site did *not* do takes anything away.
* Scores in an existing database are the old ones until they are calculated again: Administration, open the scoring settings and save them (no change needed).
