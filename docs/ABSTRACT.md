# Abstract

**Vestige Intel: Evidence-Explained Campaign Intelligence for Cyber Patrolling**

A blocked fraud operation can return with a new domain, UPI ID and phone number while keeping its template and script. Officers who check websites one complaint at a time may not see the connection. Vestige Intel is a locally deployed, agentic decision-support platform that groups NCRP complaints into suspected campaigns, shows why each link exists, and asks officers about the links it can't settle itself.

**The agent asks useful questions.** Shared evidence can mislead: a legitimate helpline or a classifieds portal can join unrelated scams. When a link rests only on such an identifier, Vestige Intel holds it instead of merging. It then ranks the open questions by how much each answer would change, and shows the officer exactly which complaints a "genuine" or "shared" answer would merge or split. The officer decides, and campaigns are recalculated.

**Every link carries its evidence.** One strong identifier, such as a UPI ID, creates a suspected link; two independent kinds of evidence make a stronger one. A payment identifier repeated across many complaints stays strong. Website-template fingerprints, look-alike domains and script similarity help follow operations that change their identifiers.

The platform reads the daily XLSX/CSV export and extracts websites, social and messaging handles, phone numbers, emails and payment identifiers from English and Tanglish text. Rules do the extraction, and an optional local language model can propose more. Every proposed value must appear in the complaint, and complainant details are kept apart from suspect details. Domains are matched against local records and authorised blacklists.

Each URL gets a read-only visit in a fresh browser session, with no form submission, payment or CAPTCHA bypass. A bounded planner chooses follow-up checks from what it finds, such as a mobile profile for suspected cloaking or QR decoding, and logs its reasons. Screenshots, page content, redirects and failure reasons are stored with SHA-256 hashes.

Configurable rules score the 16 payment flags and the website flags, giving a percentage, a Low-to-Critical level, the reasons, and any items that couldn't be assessed. Officers verify every finding. Section 79(3)(b) drafts need a second officer's approval and are never sent automatically. Monitoring raises alerts when sites change, and results export to CSV/XLSX.

On synthetic data with decoys, shared infrastructure and changing identifiers, linking reached 0.99 precision and 0.91 F1, against 0.75 for joining complaints on any shared complaint identifier. In a simulation on 20 further datasets, five officer answers in the ranked order raised F1 from 0.92 to 0.94, against 0.93 in random order. These are synthetic results, not real-world accuracy.

## Notes on claims (not part of the submission)
* Numbers come from [BENCHMARK.md](BENCHMARK.md). The ranked order does not beat a simple largest-group-first order, so claim only the comparison with random order.
* Do not claim "fewest questions", "learns from officers", or a benefit from rarity/specificity weighting: removing it changes nothing in our benchmark.
* The local language model is optional and off by default, and has not been measured.
* No word limit was found. The abstract is about 420 words; to shorten it, cut the paragraphs on capture and scoring first.
* "Vestige" is also a well-known Indian direct-selling brand; check the name before public use.
* The Section 79(3)(b) wording in the tool is a placeholder for the Legal Section.
