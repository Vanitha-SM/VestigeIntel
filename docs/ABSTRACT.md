# Abstract

**Vestige Intel: Evidence-Explained Campaign Intelligence for Cyber Patrolling**

A blocked fraud operation can return with a new domain, UPI ID and phone number while keeping its template and script. Officers who check websites one complaint at a time may not see the connection. Vestige Intel is a locally deployed, agentic decision-support platform that groups NCRP complaints into suspected campaigns, explains every link, and shows officers what their decision would change before they make it.

**Every link explains itself.** Each link lists the evidence behind it, with its type, value and weight. One strong identifier, such as a UPI ID, creates a suspected link; two independent kinds of evidence make a stronger one. A payment identifier repeated across many complaints stays strong. Website-template fingerprints, look-alike domains and script similarity help follow operations that change their identifiers.

**Officers see the effect of an answer first.** Shared evidence can mislead: a legitimate helpline or a classifieds portal can join unrelated scams. When a link rests only on such a contact or website, or only on similar wording, Vestige Intel normally holds it and asks the officer, unless other evidence supports it. Each question previews exactly which complaints would merge or split under either answer. The officer decides, the campaigns are recalculated, and the decision is logged and can be undone.

The platform reads the daily XLSX/CSV export. Rules extract websites, social and messaging handles, phone numbers, emails and payment identifiers from English and Tanglish text, and complainant details are kept apart from suspect details. A local language model is planned to propose indicators the rules miss; any value it proposes must appear in the complaint. Domains are matched against local records and authorised blacklists.

Each URL gets a read-only visit in a fresh browser session, with no form submission, payment or CAPTCHA bypass. A bounded planner chooses follow-up checks from what it finds, such as a mobile profile for suspected cloaking or QR decoding, and logs its reasons. Screenshots, page content, redirects and failure reasons are stored with SHA-256 hashes.

Configurable rules score the 16 payment flags and the website flags, giving a percentage, a Low-to-Critical level, the reasons, and any items that couldn't be assessed. Officers verify every finding. Section 79(3)(b) drafts need a second officer's approval and are never sent automatically. Monitoring raises alerts when sites change, and results export to CSV/XLSX.

On synthetic data with decoys, shared infrastructure and changing identifiers, linking reached 0.99 precision and 0.91 F1, against 0.75 F1 for joining complaints on any shared complaint identifier. These are synthetic results, not real-world accuracy.

## Notes on claims (not part of the submission)
* Numbers come from [BENCHMARK.md](BENCHMARK.md).
* Do not claim that the order of the questions is an advantage.
* Do not claim "fewest questions", "learns from officers", or a benefit from rarity/specificity weighting.
* The local language model stays "planned": the first untrained model measured (qwen3:4b) did not improve on the rules.
* Do not name other entries or quote the small AI-generated extraction test.
* No word limit was found. To shorten the text, cut the paragraphs on capture and scoring first.
* "Vestige" is also a well-known Indian direct-selling brand; check the name before public use.
* The Section 79(3)(b) wording in the tool is a placeholder for the Legal Section.
