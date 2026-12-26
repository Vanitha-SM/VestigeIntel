# Vestige Intel design system

Tokens live at the top of `web/styles.css`, shared parts in `web/ui.js`, the link graph in `web/graph.js`.

## 1. Direction: white for findings, black for the officer
The product's hardest job is keeping two things apart: what the system found, and what an officer decided. The interface gives each its own place.

* **White surfaces hold findings.** Complaints, captures, scores, suggested types and links are ink on white.
* **Black belongs to the officer.** A solid black button is the main action, a black outline marks a panel where an officer decides, and a black disc with an amber tick marks what an officer has decided.
* **Amber is the only bright colour, and it is small.** It marks waiting work, the active screen and confirmation. It is never a page or panel background; the one large piece of it is the V on the sign-in page.
* **Nothing is coloured "safe".** Low risk is grey, because a low score is not a clearance.

**Signature: one line language.** A link is drawn the same way in the graph, tables and questions.

| Line | Meaning |
|---|---|
| Double, ink | Strong: two independent kinds of evidence |
| Single, steel | Suspected: one strong identifier |
| Dashed, ochre | Held: waiting for an officer |
| Double, ink with an amber core | Confirmed by an officer |
| Dotted, grey | Removed by an officer |

## 2. Why this and not the others
| Direction | Verdict |
|---|---|
| Graphite and warm neutral | Calm, but cream paper is a worn default and dulls screenshots of captured pages |
| Deep navy and muted blue | Expected for police software; blue links, blue buttons and blue suggestions would blur together |
| Slate and teal | Close to the winner, but teal carries no meaning of its own here |
| Charcoal and violet | Distinct, but violet has nothing to do with the work |
| Cool white, ink and officer green | Built first and dropped: the dark green looked heavy on the sign-in page and buttons |
| **Neutral white, black and a little amber** | **Chosen.** Strongest contrast, no colour that competes with risk or suggestions, and the officer's part is unmistakable |

**Sign-in.** The form comes first. Behind it stands the logo's V, drawn from the middle of the form so it never crosses the headline; its inner stroke is the one large use of amber. No diagram and no sample data. Sizes are in `em` from one fluid base, so the page grows with the screen. Three layouts: beside each other, one column (phones, upright tablets), and compact (short windows, phones on their side). The whole form, with its button, is visible without scrolling from 320 x 568 up.

**Light content only.** It is used in lit offices and shown on projectors, and captured pages and documents are mostly light. A second theme would double the checking for little gain.

## 3. Colour
| Token | Value | Use |
|---|---|---|
| `--bg` | `#f7f7f7` | Page |
| `--surface` | `#ffffff` | Findings |
| `--surface-2` | `#fafafa` | Table heads, quiet insets |
| `--rail` / `--rail-on` / `--rail-ink` | `#161616` / `#2e2e2e` / `#c4c4c4` | Black menu and sign-in panel, active item, its text |
| `--fill` | `#e9e9e9` | Empty part of bars, tags |
| `--ink` | `#1a1a1a` | Text, strong links |
| `--ink-2` | `#454545` | Secondary text |
| `--ink-3` | `#626262` | Labels, notes |
| `--line` / `--line-2` | `#dedede` / `#bdbdbd` | Dividers / control borders |
| `--officer` / `--officer-strong` | `#1a1a1a` / `#000000` | Officer actions and decisions |
| `--amber` | `#ffb800` | Signal: waiting counts, active menu icon, confirmed tick and link core, the V at sign-in |
| `--officer-tint` / `--officer-line` | `#f1f1f1` / `#c6c6c6` | Hover and success fills / dividers in decision panels |
| `--steel` / `--steel-tint` | `#3c5f86` / `#e9eff6` | Suggested by rules or the model |
| `--wait` / `--wait-tint` | `#805300` / `#fbf2df` | Waiting, held, warnings |
| `--critical` / `--critical-tint` | `#a51d2d` / `#fbeaec` | Critical risk, destructive actions, errors |
| `--high` / `--high-tint` | `#b04309` / `#fcede4` | High risk |
| `--medium` | `#805300` | Medium risk |
| `--low` | `#626262` | Low risk |

Fraud types in the graph use `#1f6f8b #7a4e9c #8a5a2b #3f6b3a #9b3d6a #4a5a8a #6b6b2a #5d5d66`, always with a legend. Colour never carries meaning alone: risk has a word, links have a line style, decisions have an icon and a name.

## 4. Type
**Bahnschrift** (a DIN face that comes with Windows) for the product name, page titles and the sign-in headline, falling back to Segoe UI. **Segoe UI Variable**, falling back to Segoe UI, then **Nirmala UI**, which draws Tamil script in the same style. They come with Windows, so nothing is downloaded and the app works offline. **Cascadia Mono** or Consolas is only for things a machine reads: hashes, IDs, addresses, payment IDs. Numbers in tables use tabular figures.

| Role | Size / line | Weight |
|---|---|---|
| Page title (h1), Bahnschrift | 25 / 30 | 600 |
| Sign-in headline, Bahnschrift | 2 to 5.4 em, by screen width | 600 |
| Panel title (h2) | 15 / 22 | 600 |
| Sub-heading (h3) | 13 / 20 | 600 |
| Body | 14 / 21 | 400 |
| Table | 13 / 19 | 400 |
| Label, note | 12.5 / 18 | 400 |
| Large figure | 28 / 32 | 600 |

Nothing is smaller than 12 px. Sentence case throughout; no spaced capitals.

## 5. Space, shape, depth
Steps of 4: 4, 8, 12, 16, 24, 32. Panels pad 16 to 20. Radius 6 for controls, 10 for panels, full for marks. Panels have a border and no shadow; only things that float (dialog, search, message, menu) have one: `0 12px 32px rgb(20 20 20 / .18)`. Panels are never nested; lists inside them use dividers.

## 6. Components
* **Buttons.** `primary` (solid black) is the one main action. Default is white with a border. `danger` is red text. `quiet` has no border. Minimum height 34, 40 on touch.
* **Inputs.** White, `--line-2` border, visible label. Focus is a 2 px black ring (amber on the black menu) with an offset on every control.
* **Tables.** Sit in a `.tbl` frame that scrolls sideways by itself; long ones keep their head in view. Rows that open something have a real link.
* **Navigation.** A 216 px rail grouped by task, with counts only for work that is waiting. Below 900 px it is a drawer. Search opens with Ctrl K or `/`.
* **Tabs.** Underlined, arrow keys move between them.
* **Dialog.** Native `<dialog>`. Names the action, shows its effect, takes remarks. Escape and Cancel do nothing.
* **Decision panel.** White with a black border, used only where an officer decides.
* **Marks.** Hollow circle and "Suggested"; filled tick and "Confirmed by name"; clock and "Waiting".
* **Risk.** Critical and High are filled, Medium and Low outlined.
* **Merge and split preview.** Group sizes drawn as `5 + 4 → 9` or `11 → 9 | 1 | 1`, with the complaint numbers under it.
* **Evidence weight.** A short bar beside its number.

## 7. States
Loading shows a skeleton of the page. Empty states say what would fill them and link to that step. Errors say what failed and offer to try again. Unavailable actions are disabled for the role. "Not assessed" is always shown and never counted as clean.

## 8. Motion
120 to 180 ms, ease-out, for hover, focus, selection, dialogs and the drawer. No page-load sequences. All of it stops under `prefers-reduced-motion`.

## 9. Breakpoints
| Width | Change |
|---|---|
| Above 1180 | Graph with its details beside it |
| 900 to 1180 | Details go below the graph; two columns become one where tables need room |
| Below 900 | Rail becomes a drawer, one column, 40 px controls |
| 641 to 1100 | The queue drops payment and register columns so the decision stays in view |
| Below 640 | Table rows become labelled cards; page buttons go under the description. Records keeps its columns, with the first one pinned |
| From 1800, 2200, 3000 | The whole interface is drawn at 1.12, 1.3 and 1.7 times, through `--z` |

Check every screen at 320, 390, 768, 844 x 390, 1024, 1280, 1920 and 2560 wide.
