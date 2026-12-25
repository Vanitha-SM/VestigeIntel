# Abstract

## Full version (~415 words)

**Vestige Intel: Evidence-Explained Campaign Intelligence for Cyber Patrolling**

A blocked fraud operation can return with a new domain, UPI ID and phone number while keeping its template and method. Vestige Intel is a locally deployed, agentic decision-support platform that groups NCRP complaints into suspected campaigns and shows officers why each link exists.

**Links explain themselves and resist decoys.** Each link is weighted by evidence type and specificity. Common infrastructure and known legitimate helplines count for little. A payment identifier repeated across many complaints stays strong. An identifier that joins complaints with clearly different narratives is flagged as a possible shared or decoy contact. It keeps its weight, but a link resting only on it merges campaigns only when other evidence corroborates it; otherwise it waits for officer review. One strong identifier creates a suspected link, and two independent kinds of evidence make a stronger one. Scam-kit fingerprints and method similarity follow operations that rotate identifiers. Officers can remove any link and see the campaign recalculated.

The platform reads the daily XLSX/CSV export. Patterns, NLP and a local LLM (Ollama) extract URLs, domains, Instagram, Facebook, Telegram and WhatsApp handles, phone numbers, emails, UPI IDs, crypto wallets and payment links from English and Tanglish text. Every value is checked against the source, and complainant details are kept apart from suspect details. Domains are matched against local records and authorised blacklists, including look-alike and TLD variants, with source, date and status recorded.

Every URL is visited read-only in a disposable, isolated browser, with no form submission, payment or CAPTCHA bypass. A bounded planner then chooses follow-up checks from what it finds, such as a second profile to detect cloaking, QR decoding, or RDAP, DNS and certificate lookups, and logs each decision. Screenshots, page text, redirects and failure reasons are stored with SHA-256 hashes under role-based access, supporting Section 63(4) certification.

Configurable rules score the 16 payment flags and the website flags, showing a percentage, a Low-to-Critical level, the reasons and any items that couldn't be assessed. New rules and categories are added through configuration. In scoring, the LLM only recommends the website and fraud type. Officers accept, reject or modify every finding. Section 79(3)(b) drafts go to the specially authorised officer, and nothing is sent automatically. Monitoring raises alerts when sites change, and results export to CSV/XLSX.

On synthetic data containing decoys, shared infrastructure and rotating operations, linking reached 0.99 precision and 0.91 F1, against 0.75 for connected components and 0.12 for infrastructure-only linking, misplacing 1.6 complaints per dataset instead of 19.

## Short version (~250 words)

**Vestige Intel: Evidence-Explained Campaign Intelligence for Cyber Patrolling**

A blocked fraud operation can return with a new domain, UPI ID and phone number while keeping its template and method. Vestige Intel is a locally deployed, agentic decision-support platform that groups NCRP complaints into suspected campaigns and shows officers why each link exists.

**Links explain themselves and resist decoys.** Each link is weighted by evidence type and specificity; common infrastructure and known helplines count for little, while repeated payment identifiers stay strong. An identifier joining clearly different narratives is flagged as a possible decoy and, unless other evidence corroborates the link, waits for officer review. One strong identifier creates a suspected link; two independent kinds of evidence make a stronger one. Scam-kit fingerprints and method similarity follow rotating operations. Officers can remove any link and see the campaign recalculated.

Patterns, NLP and a local LLM extract indicators from English and Tanglish text; every value is checked against the source and complainant details are kept apart. Every URL is visited read-only in a disposable browser, and a bounded planner chooses and logs follow-up checks. Evidence is stored with SHA-256 hashes under role-based access. Configurable rules score payment and website flags with reasons; the LLM only recommends website and fraud type. Officers accept, reject or modify every finding, and Section 79(3)(b) drafts go to the authorised officer, never sent automatically.

On synthetic data with decoys, shared infrastructure and rotating operations, linking reached 0.91 F1 against 0.75 for connected components and 0.12 for infrastructure-only linking.

## Notes on claims
* Numbers: `docs/BENCHMARK.md` (5 seeds, ~193 complaints each). "Connected components" here is the stronger baseline (over complaint identifiers only); the any-shared-value variant scores 0.16.
* Extraction F1 is deliberately not quoted: on our own generated text it is near-perfect by construction. Measure it on annotated real narratives.
* Name: no GitHub repository uses "Vestige Intel". A web/trademark search could not be completed from this environment; note that "Vestige" is a well-known Indian direct-selling brand, so check before public use.
* The two legal references (Section 63(4) BSA, Section 79(3)(b) IT Act) are used only as the requirement document uses them; the notice text is a placeholder for the Legal Section.
