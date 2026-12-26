<div align="center">

<img src="docs/assets/logo.svg" alt="Vestige Intel logo: a white V on a black tile" width="84">

# Vestige Intel

**See the operation behind the signal.**

Campaign intelligence for cybercrime complaints. It groups related reports, shows the evidence behind every link,<br>
and leaves each decision to an officer.

![Python](https://img.shields.io/badge/Python-161616?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-161616?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-161616?logo=sqlite&logoColor=white)
![Runs on one computer](https://img.shields.io/badge/Runs_on-one_computer-FFB800?labelColor=161616)

[Overview](#overview) · [Features](#features) · [Screenshots](#screenshots) · [Architecture](#architecture) · [Workflow](#investigation-workflow) · [Get started](#getting-started) · [Results](#measured-results) · [Security](#security-and-evidence-integrity) · [Limitations](#current-limitations) · [Docs](#documentation)

</div>

<br>

![A suspected campaign of 14 complaints drawn as a graph. A side panel explains one link: same crypto wallet, same UPI ID, same website and similar wording, each with its weight.](docs/assets/screenshots/campaign.png)

<p align="center"><sub>One suspected campaign and the reason two of its complaints are joined. Every complaint, website and payment ID in these screenshots is invented.</sub></p>

> [!NOTE]
> Vestige Intel is a working prototype, built for the TN Police Hackathon 2026 problem statement *Agentic AI for Cyber Patrolling & Digital Intelligence*. It has been tested on invented and computer-generated data only, never on real complaints. See [Current limitations](#current-limitations).

## Overview

**The problem.** When a fraud website is blocked, the group behind it can return with a new domain, UPI ID and phone number while keeping the same page design and the same story. Officers who read complaints one at a time may not see the connection. Joining complaints on any shared detail fails the other way: a courier helpline or a classifieds site mentioned by many victims pulls unrelated cases together.

**What Vestige Intel does.** It reads a complaint export (XLSX or CSV), finds the websites, phone numbers, payment IDs and handles in it, records evidence from each website, scores the risk, and groups complaints into *suspected campaigns*.

**What makes it useful.**

- **Every link explains itself.** A link lists what the two complaints share and how much each item counts.
- **Changed details can still be followed.** Page-layout fingerprints, look-alike domains and similar wording connect waves of one operation.
- **Doubtful links wait.** A link that rests only on a shared helpline or portal is normally held for an officer instead of merging two cases.
- **Officers see the effect first.** Each question previews which complaints an answer would merge or split.

## Features

| Capability | What it does | Status |
|---|---|---|
| Complaint import | Reads XLSX and CSV, finds the header row and columns, reports cells it cannot read | Working on sample files |
| Detail extraction | Finds websites, phones, emails, UPI IDs, bank accounts, wallets and social handles, including disguised ones such as `site(dot)top` | Working; pages named only in words are missed |
| Confirmed ownership | A phone, payment ID, account, email or handle links complaints only after an officer confirms it is the suspect's | Working |
| Website capture | Read-only visit with screenshot, page source, redirects, SHA-256 hashes and failure reasons | Working on local replica sites; not tried on live sites |
| Follow-up checks | A bounded planner uses fixed rules to choose extra checks, such as a mobile view or QR decoding, and logs why | Working |
| Risk profile | 37 website red flags and 16 payment red flags, each with a written reason; a page that was not read is *Not assessed*, never *Low* | Working; see [results](#measured-results) |
| Campaign linking | Typed, weighted evidence; *suspected*, *strong* and *held* links; questions with a merge or split preview | Working |
| Type suggestions | Rules suggest a website type and a fraud type; an optional local language model adds its own suggestion beside them | Rules working; the model is not in this repository |
| Draft notices | Section 79(3)(b) drafts as DOCX and PDF from confirmed facts only, approved by a second person | Working; wording awaits legal review |
| Monitoring | Checks websites again and raises alerts on changed content, payment IDs, addresses or certificates | Working on replicas; scheduled checks are off by default |
| Records and export | One consolidated record for each website, as CSV or XLSX | Working |
| Live domain lookups | RDAP, DNS and TLS details | Off by default; tried on eight well-known legitimate domains |

[docs/TRACEABILITY.md](docs/TRACEABILITY.md) lists every requirement with its status, its limits and the test that proves it.

## Screenshots

Taken from the running application with its built-in demo data.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/assets/screenshots/officer-questions.png" alt="Suspected campaigns page with two questions. Each possible answer shows whether campaigns would merge, split or stay the same."><br><b>Officer questions.</b> Each answer shows what it would merge or split before it is chosen.</td>
<td width="50%" valign="top"><img src="docs/assets/screenshots/overview.png" alt="Overview page listing work waiting for an officer, websites by risk level, and the largest suspected campaigns."><br><b>Overview.</b> Waiting work first, then risk levels and the largest campaigns.</td>
</tr>
<tr>
<td valign="top"><img src="docs/assets/screenshots/evidence.png" alt="Evidence tab with the captured demo page of an invented bank, its address, capture time, redirects and SHA-256 hashes."><br><b>Evidence.</b> The captured page with its source address, time, redirects and hashes. This one is a labelled demo replica of an invented bank.</td>
<td valign="top"><img src="docs/assets/screenshots/risk-profile.png" alt="Risk profile tab with a score of 95.6 percent, strength by area, and a list of red flags with Confirm and Dismiss buttons."><br><b>Risk profile.</b> Every red flag has a reason, and an officer confirms or dismisses it.</td>
</tr>
</table>

![Draft notices page with one draft awaiting approval, with preview, DOCX and PDF buttons, file hashes, and Approve and Reject buttons.](docs/assets/screenshots/notices.png)

**Notices.** A second person approves or rejects each draft. The system never sends one.

## Architecture

One Python process serves the API and the browser interface. Data stays in a SQLite database and an evidence folder on the same computer.

```mermaid
flowchart TB
  UI["Browser interface<br/>plain JavaScript, no build step"] <--> API["FastAPI application<br/>sign-in, roles, permission checks"]

  subgraph SRC["Inputs"]
    direction LR
    X["Complaint export<br/>XLSX or CSV"] ~~~ W["Websites: local replicas,<br/>live sites off by default"] ~~~ C["config/*.yaml<br/>rules, weights, categories"]
  end

  subgraph PIPE["Processing pipeline"]
    direction LR
    P1["Extract<br/>details"] --> P2["Plan and<br/>capture"] --> P3["Analyse page,<br/>payment, domain"] --> P4["Score risk,<br/>suggest type"] --> P5["Link into<br/>campaigns"]
  end

  OFF["Officer decisions<br/>ownership, links, types, notices"]
  LLM["Optional local model<br/>through Ollama"]

  subgraph KEEP["Kept on this computer"]
    direction LR
    DB[("SQLite<br/>database")] ~~~ EV[("Evidence files<br/>SHA-256 hash chain")] ~~~ OUT["Draft notices,<br/>CSV and XLSX exports"]
  end

  API --> OFF
  SRC --> PIPE
  API --> PIPE
  LLM -.->|suggests types| PIPE
  OFF -->|recalculates| PIPE
  PIPE --> KEEP
  OFF --> KEEP
```

Module details, the linking algorithm, the scoring formula and the data model are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Investigation workflow

White steps are automatic. Black steps belong to an officer. When an officer confirms a detail or answers a question, the links are worked out again.

```mermaid
flowchart TB
  subgraph AUTO["Automatic"]
    direction LR
    A["Import<br/>complaints"] --> B["Extract<br/>details"] --> C["Capture<br/>websites"] --> D["Score risk,<br/>suggest type"] --> E["Link into<br/>campaigns"]
  end
  subgraph OFFICER["Officer"]
    direction LR
    F["Confirm whose<br/>details they are"] --> G["Answer questions,<br/>check links"] --> H["Confirm flags<br/>and type"] --> I["Create a<br/>draft notice"] --> J["Second person<br/>approves or rejects"]
  end
  AUTO --> OFFICER
  classDef auto fill:#ffffff,stroke:#161616,color:#161616
  classDef officer fill:#161616,stroke:#FFB800,stroke-width:2px,color:#ffffff
  class A,B,C,D,E auto
  class F,G,H,I,J officer
```

| The system | The officer |
|---|---|
| Finds details and suggests whose they are | Confirms: suspect's, victim's or neither |
| Joins complaints and holds doubtful links | Confirms or removes links, answers questions |
| Scores risk and suggests types | Confirms or dismisses red flags, decides the type |
| Fills a draft from confirmed facts | Reviews it; a second person approves or rejects |

A notice is refused until an officer has decided the website's type, and nobody can approve their own draft.

## Technology

| Area | Used here |
|---|---|
| Interface | HTML, CSS and plain JavaScript; no framework, no build step, no external assets |
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Storage | SQLite and a local evidence folder |
| Capture | Playwright with Chromium, zxing-cpp for QR codes, dnspython |
| Documents | openpyxl, python-docx, ReportLab |
| Rules and matching | YAML rules, TF-IDF similarity, SimHash page fingerprints |
| Local model (optional) | Ollama with a fine-tuned Qwen3-4B; training code in [training/](training/README.md) |
| Testing | pytest, and benchmark scripts in `bench/` |

There is no cloud service, paid API, container setup or CI pipeline.

## Getting started

### Requirements

- Python on your `PATH`. Tested with Python 3.13 on Windows 11; `setup.sh` is provided for Linux and macOS but has not been tested there.
- Internet access for the first setup only, to install the Python packages and Chromium. After that, the demo runs offline.
- Optional: [Ollama](https://ollama.com) with your own build of the type model. Without it, the rules answer alone and the app says so.

### 1. Get the code

```bash
git clone https://github.com/Vanitha-SM/VestigeIntel.git
cd VestigeIntel
```

### 2. Install

Windows (PowerShell):

```powershell
.\setup.ps1
```

If Windows blocks the script, run `powershell -ExecutionPolicy Bypass -File .\setup.ps1`.

Linux or macOS:

```bash
bash setup.sh
```

Both create `.venv`, install `requirements.txt` and download Chromium for screenshots. `requirements-lock.txt` records the exact versions tested.

### 3. Start

```powershell
.\.venv\Scripts\python.exe run.py
```

```bash
.venv/bin/python run.py
```

Open **http://127.0.0.1:8000**. The first start creates the database and three accounts, and writes their passwords to `data/initial_credentials.txt`.

| Account | For |
|---|---|
| `analyst` | Import, review, capture, draft notices, export |
| `officer` | The same, plus approving notices and seeing complainant details |
| `admin` | Users, audit trail and configuration; no case evidence |

### 4. Check that it works

1. Sign in as `analyst` and choose **Load the demo dataset** on the Overview page.
2. Wait about a minute and a half. It imports 73 invented complaints and captures 21 web addresses from replica sites on your own computer.
3. Open **Confirm details** and confirm a few, then open **Campaigns** and select the largest one.

[docs/DEMO.md](docs/DEMO.md) has a timed walk-through. To start again from nothing, stop the app and delete `data/`. **This also deletes every case and all evidence in it.**

## Configuration

Behaviour lives in YAML files, not in code. An administrator can also edit them in the app, where each change is checked and logged.

| File | Controls |
|---|---|
| `config/settings.yaml` | Address and port, network switches, roles, local model, monitoring |
| `config/linking.yaml` | Evidence weights, link tiers, handling of shared details |
| `config/scoring.yaml` | Website red flags, risk levels, minimum scores |
| `config/payment_flags.yaml` | The 16 payment red flags |
| `config/categories.yaml` | 21 website types and 12 fraud types |
| `config/known_legit.yaml` | Known helplines, platforms, official sites and shared hosts |
| `config/notice_templates.yaml` | Draft notice wording |

The app needs no environment variables and no `.env` file. Two are available:

| Variable | Purpose | Required |
|---|---|---|
| `VESTIGE_DATA_DIR` | Keep the database, evidence and exports in another folder | No |
| `VESTIGE_DB` | Use a database file at another path | No |

Live website capture and live lookups are off. Read [Going live](docs/HANDOVER.md#5-going-live-checklist) before changing that: capture of real sites needs legal authorisation and a controlled network.

## Project structure

```text
VestigeIntel/
├── run.py            starts the app and the demo replica sites
├── vestige/          application: import, capture, scoring, linking, notices, API
├── web/              browser interface
├── config/           rules, weights, categories, roles and wording
├── mock_sites/       replica websites for the offline demo
├── sample_data/      invented complaints and sample domain records
├── tests/            pytest suite
├── bench/            benchmarks for linking, scoring and extraction
├── tools/            dataset, training and lookup-check scripts
├── training/         text and settings used to fine-tune the local model
├── dataset/          instructions for collecting human-written test complaints
└── docs/             architecture, results, demo, handover
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Last run on 27 December 2026: **256 passed, 1 skipped**. The skipped file covers model training and needs PyTorch. The tests cover the requirement list from start to finish, extraction, linking, officer questions, risk scoring, capture faults, notices, permissions and configuration checks.

## Measured results

> [!IMPORTANT]
> All figures come from computer-generated or AI-written data, and we wrote the generator. They do not show accuracy on real complaints.

**Linking**, average of five generated sets of about 193 complaints, after a simulated officer has confirmed the shared details:

| Method | Precision | Recall | F1 | Complaints in a wrong group |
|---|---:|---:|---:|---:|
| **Vestige Intel** | **1.000** | 0.833 | **0.906** | **0.0** |
| Join on any shared complaint detail | 0.687 | 0.814 | 0.745 | 18.8 |
| Join on any shared value, including hosting | 0.091 | 0.899 | 0.164 | 120.2 |

- **Before any officer confirmation, F1 is 0.47**, because unconfirmed details do not link.
- On one generated file of 1,000 complaints, F1 is 0.917.
- **Risk score**, on 20 made-up check pages: 6 of 10 fraud pages were High or Critical. One of 10 honest pages was wrongly High.
- **Fraud type**, on 432 AI-generated complaints kept out of training: the local model was right for 87%, the rules for 51%.

Repeat the linking figures with `python -m bench.evaluate` and `python -m bench.large_sets`, using the Python in `.venv`. Method, ablations and weak results are in [docs/BENCHMARK.md](docs/BENCHMARK.md) and [docs/MODEL_TEST_PLAN.md](docs/MODEL_TEST_PLAN.md).

## Security and evidence integrity

- **Read-only capture.** The app never fills in forms, signs in, pays or solves a CAPTCHA. Only GET and HEAD requests leave the capture browser, and private network addresses are refused.
- **Provenance.** Each capture keeps its address, time, redirects and SHA-256 hashes. Evidence and audit entries form hash chains that can be checked in the app.
- **Hostile input.** Text from complaints and captured pages is escaped, and captured HTML is served only as plain text.
- **Privacy.** The complainant's name and contact fields are never used for linking, are masked for roles without permission, and are logged when viewed in full. The complaint text itself is not masked.
- **Access.** Every role has listed permissions, passwords are stored as salted PBKDF2 hashes, and five wrong passwords in a row lock a name for 15 minutes.
- **Secrets.** The repository holds none. `data/`, which contains the first passwords, is ignored by git.

**Known security limits**

- The hash chain has no secret key, so someone who can write to the database could rebuild it.
- The database and evidence files are not encrypted by the app. Use disk encryption.
- `data/initial_credentials.txt` is plain text. Change the passwords and delete it after the first sign-in.
- The sign-in lock can be triggered on purpose by someone else.
- A domain could switch its address between the safety check and the connection. Live capture therefore needs a firewall as well.

The app makes no claim of forensic certification or legal compliance, and it does not produce the Section 63(4) BSA certificate.

## Current limitations

- **No real data yet.** No real complaints, human-written complaints or officer trials have been used.
- **Live websites are untested.** Capture has run only on local replicas and a local test server. Social platforms often demand a sign-in, which is recorded as the reason a page was not read.
- **The model file is not included.** You must train and build it yourself, and hostile text can still influence it. It only suggests.
- **Tamil support is partial.** Web addresses, numbers and payment IDs are read, but the phrase rules for Tamil are weak, and no native speaker has checked the Tamil training text.
- **Notice wording is a placeholder** until a legal team approves it.
- **One desk at a time.** SQLite and a single background worker suit one computer, not several stations.

## Roadmap

| Stage | Item |
|---|---|
| **Implemented** | The full flow from import to approved draft, the demo, benchmarks and the optional local model |
| **In progress** | Collecting human-written complaints in Tamil, Tanglish and English. The workbooks and [instructions](dataset/README.md) are ready; none have been collected yet |
| **Planned** | A test on authorised real complaints; an authorised live-capture test; legal review of the notices; a review of the Tamil text by a native speaker |
| **Under consideration** | Early warnings from certificate logs; PostgreSQL for several desks |

## Documentation

| Read this | For |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Pipeline, linking, scoring and data model |
| [Handover guide](docs/HANDOVER.md) | Code map, common changes, going live |
| [Demo guide](docs/DEMO.md) | Timed walk-through and what to explain |
| [Requirement check](docs/TRACEABILITY.md) | Each requirement, its status and its test |
| [Benchmark](docs/BENCHMARK.md) | Data, method, results and weak spots |
| [Model test plan](docs/MODEL_TEST_PLAN.md) | How the local model was tested and where it failed |
| [Comparison](docs/COMPARISON.md) | Ideas taken from three earlier projects, and what changed |
| [Product](PRODUCT.md) and [design system](DESIGN.md) | Who it is for and how the interface works |

## Contributing and license

This is a hackathon team project with no public contribution process yet. Team members should start with the [handover guide](docs/HANDOVER.md).

**No license has been chosen**, so no permission to reuse the code is given.

## Acknowledgements

Three earlier projects shaped the design. [docs/COMPARISON.md](docs/COMPARISON.md) names them and says what was taken from each. Vestige Intel is built on FastAPI, Playwright, openpyxl, python-docx, ReportLab, zxing-cpp, dnspython, Ollama and Qwen3.
