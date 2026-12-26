# Abstract

**Vestige Intel: Evidence-Explained Campaign Intelligence for Cyber Patrolling**

A blocked fraud operation can return with a new domain, UPI ID and phone number while keeping its template and script. Officers who check websites one complaint at a time may not see the connection. Vestige Intel is a locally deployed, agentic decision-support platform that groups NCRP complaints into suspected campaigns, explains every link, and shows officers what their decision would change before they make it.

**Every link explains itself.** Each link lists the evidence behind it, with its type, value and weight. One strong identifier, such as a UPI ID, creates a suspected link; two independent kinds of evidence make a stronger one. A payment identifier repeated across many complaints stays strong. Website-template fingerprints, look-alike domains and script similarity help follow operations that change their identifiers.

**Officers see the effect of an answer first.** Shared evidence can mislead: a legitimate helpline, a classifieds portal or a ready-made page design can join unrelated scams. When a link rests only on something like that, or only on similar wording, Vestige Intel normally holds it and asks the officer, unless other evidence supports it. Each question previews exactly which complaints would merge or split under each answer. The officer decides, the campaigns are recalculated, and the decision is logged and can be undone.

The platform reads the daily XLSX/CSV export. Rules extract websites, social and messaging handles, phone numbers, emails and payment identifiers from English and Tanglish text, and suggest whether each belongs to the suspect or the complainant. A phone number, account or payment ID links complaints or enters a notice only after an officer confirms it is the suspect's. Domains are matched against local records and authorised blacklists.

A fine-tuned language model, running on the same computer, suggests the fraud type and website type beside the rules' own answer. It only suggests: an officer confirms the type, and if the model is unavailable the rules' answer stands alone.

Each URL gets a read-only visit in a fresh browser session, with no form submission, payment or CAPTCHA bypass. A bounded planner uses fixed, logged rules to choose follow-up checks from what it finds, such as a mobile profile for suspected cloaking or QR decoding, and logs its reasons. Screenshots, page content, redirects and failure reasons are stored with SHA-256 hashes.

Configurable rules score the 16 payment flags and the website flags, giving a percentage, a Low-to-Critical level, the reasons, and any items that couldn't be assessed. Officers verify every finding. Section 79(3)(b) drafts need a second officer's approval and are never sent automatically. Monitoring raises alerts when sites change, and results export to CSV/XLSX.

**What has been tested.** A working prototype runs the whole flow, from import to draft notice, on invented complaints and offline replica websites. On five computer-generated sets of about 193 complaints each, with decoys, shared infrastructure and changing identifiers, linking reached 0.91 F1 (0.83 recall) once officers had confirmed whose details were whose, against 0.75 F1 for joining complaints on any shared complaint identifier. On one generated file of 1,000 complaints it reached 0.92 F1. On separate AI-generated complaints kept out of its training, the model suggested the right fraud type for 87% (rules: 51%) and the right website type for 97% (rules: 33%). None of these figures measure accuracy on real complaints. Next, we plan to test on complaints written by people and, with authorisation, on real ones.

## Notes on claims (not part of the submission)
* Numbers come from [BENCHMARK.md](BENCHMARK.md).
* The 0.91 F1 belongs to sets of about 193 complaints and the 0.92 to one file of 1,000. Always say "generated", and claim nothing for larger files.
* No complaint was put in a wrong group in those sets (precision 1.000). Do not write that as "100% accurate": it is generated text, and recall is 0.83.
* "Agentic" means the planner picks follow-up checks from what a page shows, within limits, and logs why. Its rules are fixed. Do not say it reasons or learns.
* Do not claim that the order of the questions is an advantage.
* Do not claim "fewest questions", "learns from officers", or a benefit from rarity/specificity weighting.
* The 0.91 F1 assumes officers have confirmed every shared detail; before any review it is 0.47, because unconfirmed details don't link. Keep "once officers had confirmed".
* Model figures come from [MODEL_TEST_PLAN.md](MODEL_TEST_PLAN.md): 432 complaints, 261 with a page. Always say "AI-generated". It broke 3 fraud answers the rules had right, and hostile text can still
  sway it, so never say it replaces the officer. It is not used to find details or to decide whose they are; it failed that test.
* Do not say complainant details are reliably kept apart: the rules miss many in unusual wording, which is why an officer confirms.
* Do not name other entries or quote the small AI-generated extraction test (16 sentences).
* No word limit was found. To shorten the text, cut the paragraphs on capture and scoring first.
* "Vestige" is also a well-known Indian direct-selling brand; check the name before public use.
* The Section 79(3)(b) wording in the tool is a placeholder for the Legal Section.
