# Human-written complaint dataset

Complaints in **Tamil script, Tanglish and English**, written by people, using **invented details only**. It is for improving text
extraction and for measuring it honestly. No complaints have been collected yet.

Everything the tool creates goes to `dataset/private/`, which git ignores: workbooks, returned text and the list of who is in the
test portion. Back that folder up yourself.

## Rules
1. **Invented details only.** Writers take phone numbers, UPI IDs, websites and so on from the list in their own workbook. Real complaints,
   copied messages, and details of real people are not accepted. The details are random: a number could still belong to someone by chance,
   so nobody may call, pay, message or visit them, and the dataset should not be published without checking that first.
2. **The test portion is never used for tuning.** About a third of the writers are put in it at random before anyone writes. It is split
   by writer, because one person's sentences resemble each other. Nobody reads its text or its mistakes to change rules, prompts or models.
3. **AI text is kept apart.** Every row says whether a person wrote it, AI helped, or AI wrote it. AI rows go to their own portion
   (`ai`), even from a test writer, and are never scored together with human text. This relies on writers being honest.

## For the coordinator
1. Create one workbook per writer (run it again later to add writers; existing ones do not change):
   ```
   python tools/dataset.py pack --writers 6
   ```
   After a change to the workbook layout, `python tools/dataset.py rebuild` rewrites the blank ones with the same writers, details and
   split. It stops if any of them has writing in it.
2. Send each person their own file from `dataset/private/packs/`. Give each file to one person only. Do not tell writers which portion
   they are in: `dataset/private/registry.json` records it.
3. Check each returned file. Rows with problems are listed and left out until fixed; checking the same file again replaces its rows.
   ```
   python tools/dataset.py check path/to/W01.xlsx
   ```
   * *Must be fixed by the writer*: a missing choice (language, how it was written, fraud type, or website type when a fraudster's website is used), a wrong code, or a repeated text.
   * *Please look*: something looks like a detail that was not issued, or a code does not match the text. If it is a real detail, ask the
     writer to replace it. If it is harmless (digits spelled as words, for example), accept it with `--reviewed 4,9`.
     Do not ask writers to tidy up messy spelling: that is what we want to measure.
4. See how much there is:
   ```
   python tools/dataset.py status
   ```

**Target:** at least 6 writers with 30 complaints each, about 10 per language, and at least 2 test writers who write Tamil script. With
only 50 values in a language a score can easily be off by 10 points, so always quote the number of values beside it.

## For writers
The full instructions are on the first sheet of the workbook. In short: write the way you really type, take every number and ID from the
sheet "Your details", type the codes you used, choose the fraud type (and website type, if there is a website) after writing, and be
honest about AI help. There is no example complaint, so that people do not copy its style.

## Measuring
```
python -m bench.extraction --cases human-dev --misses    # for improving the rules
python -m bench.extraction --cases human-test            # totals only; every run is logged with its commit
python -m bench.extraction --cases ai                    # AI text, reported separately
```
Add `--model qwen3:4b` to compare with a local model. Run `human-test` only after a change is finished and committed.
The tool hides test mistakes and refuses edited files, but it cannot stop someone from opening them. That part is up to us.

Existing text that is **AI-generated**, not human: `bench/extraction_cases.yaml`, `bench/extraction_cases_unseen.yaml`, and the narratives
in the synthetic generator and the demo data.
