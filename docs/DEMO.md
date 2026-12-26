# Demo run

Everything on screen is invented: 73 complaints and the replica sites in `mock_sites/server.py`. Each replica shows a red DEMO REPLICA banner,
runs on this computer only, and cannot send or store what is typed. Domain information is labelled fixture data.

## The flow, timed on 26 December 2026
One run from an empty database, clicked by a script on the project laptop. These are the app's times; talking and reading come on top.

| Step | Where | App time |
|---|---|---:|
| 1. Import 73 complaints, capture 21 web addresses, link | Dashboard, *Load synthetic demo dataset* | 84 s |
| 2. Confirm whose the 19 shared details are | Confirm details | 14 s (0.7 s each) |
| 3. See why complaints are linked | Campaigns, first campaign; the best-supported link is open, click any other | 1.5 s |
| 4. Confirm two red flags and one payment ID | The campaign's `quickprofit-trade.top`, Risk profile and Payment tabs | 4.4 s |
| 5. Confirm the type | Verify & notice | 2.1 s |
| 6. Draft the notice | Same tab | 1.5 s |
| **Total** | | **about 1 min 48 s** |

## Where it stalls or needs explaining
| Point | What to do or say |
|---|---|
| **Import takes 84 s**, about 3.3 s for each web address, each in a fresh browser | Import before the audience arrives, or talk over it |
| **19 details to confirm**, one by one | Confirm 3 or 4 aloud, for example `qpdesk77@ybl` (suspect's) and the courier helpline `9840090001` (neither); do the rest beforehand |
| The helpline is suggested as the suspect's | A wrong suggestion, and a good example of why an officer decides |
| Campaigns already exist before any confirmation | Websites link without confirmation; phones, payment IDs and accounts do not |
| Only 36% of the links in the largest campaign are strong | "Strong" needs two independent kinds of evidence. The rest are suspected links, which also join complaints. The app calls this share "confidence" in its data; it is not the chance that the campaign is real |
| Rules and model disagree on some sites | Show `cloak-rewards.click`: the officer must choose. Scores shown are from AI-generated test data only |
| The model calls the expired page "benign" | Only a type suggestion; risk and queue place do not change |
| Two shared portal addresses show "Rules only" | Unrelated complaints name the portal, so their text says nothing about it |
| The notice's opening paragraph is a fixed template for the type | It says payments go to accounts "not associated with any registered entity", which nobody confirms in the app. Legal wording is the team's to settle |
| The notice needs a second person | Sign in as `officer` to approve; the drafter cannot |
| `t.me` address on one profile | Used to show that profiles are handled; the page itself is an invented preview |
| Demo QR codes are readable | They must be, to show decoding. Ask people not to scan them; nobody has checked whether the invented UPI IDs exist |

## What changed when the replicas were restyled (26 December 2026)
Same complaints, before and after, with nothing tuned to the result. Real names were replaced by invented ones: Neithal Bank, Maruthanila State
Police, Zuvano.

* **Campaigns:** the same 8, with the same members. In the QuickProfit campaign (13 complaints) strong links fell from 42 to 0 before officers
  confirm details; after confirmation it has 14 complaints and 31 strong links. Cause: linking keeps one page fingerprint for each domain, the
  last one captured. The restyled deposit page now has enough structure to get its own fingerprint, and it replaces the home page's.
* **Risk levels:** none changed. The shared portal went from 5.5% to 4.8% (Low). The invented bank, police and shop no longer trigger the checks that protect
  real brands (look-alike domain and false identity), because invented brands are not on the protected list. The shop page also lost two page-content flags (C2, C10), and the QuickProfit deposit page gained one (C1).
* **Type suggestions:** the rules changed nowhere. The model changed on one site: the refund portal went from "Fake government website" to "Fake customer-care/support website", so it
  now differs from the rules.
