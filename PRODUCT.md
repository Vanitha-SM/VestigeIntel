# Product


## Platform

web

## Users
Police officers, cybercrime investigators, technical analysts and their supervisors, at a desk in an office, working through complaints and suspicious websites for hours at a time. A technical jury will also see it on a projector.

## Product Purpose
Vestige Intel groups cybercrime complaints into suspected campaigns, explains every link, and shows an officer what a decision would change before it is made. Success is an officer who can say why two complaints were joined, and who decided it.

## Positioning
Every link lists its evidence, and every question previews which complaints would merge or split.

## Operating Context
Daily NCRP export in, website capture, confirmation of whose details are whose, linking questions, website review, a draft Section 79(3)(b) notice for a second officer. Runs on one computer.

## Capabilities and Constraints
- Rules and a local model suggest; officers decide. Nothing unconfirmed enters a notice. Nothing is sent by the system.
- A "benign" suggestion never lowers risk or hides a site.
- Plain JavaScript, no build step, no network requests for assets. Complaint and page text is hostile input and is always escaped.
- Roles limit what each person can do.

## Evidence on Hand
An invented demo dataset (73 complaints, 21 replica websites) and generated benchmarks. There are no real complaints, users or testimonials; do not imply any.

## Product Principles
1. Show why before asking what to do.
2. Never let a suggestion look like a decision.
3. Say what is missing or not assessed.
4. Every consequential action is named, previewed where possible, and logged.

## Accessibility & Inclusion
WCAG 2.2 AA contrast, full keyboard use, no meaning by colour alone, reduced motion respected. Complaints may be in English, Tanglish or Tamil script.
