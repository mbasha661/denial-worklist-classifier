# Denial worklist classifier - Python RPA project

An AR analyst opens the payer denial export every morning, reads each denial code, decides
whether to resubmit, appeal, bill the patient or send the claim to coding, and writes the
decision and the deadline into a worklist. It takes about 40 seconds a claim and there are
60 to 200 a day. This project does that first pass in a fraction of a second and leaves a
worklist a person can work from: every claim gets an action, a reason in plain English, a
priority, a deadline date and a queue, and anything the rules cannot answer goes to a person
instead of being guessed.

This is project 2 of the Python half of a two-tool RPA portfolio. Project 1 is the
[claim status checker](https://github.com/mbasha661/claims-status-automation), which drives a
payer portal. This one is the denial side of the same job: a rules engine, a config file an
analyst can edit, and a worklist instead of a browser. The same process is also the spec for
the UiPath REFramework denial bot (dispatcher and performer with an Orchestrator queue), so
the two can sit side by side in an interview.

**All data is synthetic.** Every claim ID, payer, amount, date and remark in this repository
is invented by `scripts/make_denial_export.py`. There is no real patient data, no PHI, and no
connection to any payer, clearinghouse or employer system. A production version would hold
PHI and would need written approval, masked logging, encrypted storage and a check of each
payer's contract on automated processing.

## What it does

1. Reads `data/input/denial_export.xlsx`: claim ID, payer, date of service, billed, allowed,
   paid, CARC, RARC, the payer's remark text, denial date and days since denial.
2. Checks each row before judging it. A blank claim ID, a date it cannot read or a blank
   billed amount is a data error: the row goes to the exceptions sheet and is never classified
   on a guess.
3. Looks the CARC up in `config/rules.yaml`, payer override first, then the national rule, and
   takes the action, the reason and the base priority from there.
4. Applies the escalation rules from the same file: a denial over 90 days old moves up one
   priority, over 120 days goes straight to P1 with a note for the AR lead, and an open balance
   over $5,000 moves a P3 or P4 up one level.
5. Works out the deadline date from the rule's filing window and the run date, and the queue
   from the action.
6. Writes `data/output/denial_action_worklist.xlsx`: the original columns plus action, reason,
   priority, deadline date, assigned bucket, open balance and the rule that was applied; a
   summary sheet with counts and dollars by action, priority and queue; and an exceptions
   sheet for the rows that need a person.
7. Logs every claim to the console, to a readable text log and to a JSON-lines log, all with
   the run ID, and prints a run summary at the end.

## The rule table in plain English

Twenty CARC codes, as shipped in `config/rules.yaml`. Priority P1 means act today, P2 this
week, P3 routine, P4 low. Days is the filing window the deadline is counted from.

| CARC | What the payer means | Action | Priority | Days |
| --- | --- | --- | --- | --- |
| CO-16 | Missing information or a billing error | Resubmit a corrected claim | P2 | 30 |
| CO-18 | Exact duplicate claim or service | Human review: confirm and void, or appeal if never paid | P2 | 20 |
| CO-29 | Filing limit expired | Appeal with proof of timely submission | P1 | 15 |
| CO-45 | Charge exceeds the fee schedule | Human review: contractual write-off, do not bill the patient | P4 | 15 |
| CO-97 | Bundled into another service already paid | Human review: coding check for a modifier, then appeal | P3 | 20 |
| CO-197 | No prior authorization on file | Appeal with a retro authorization | P1 | 30 |
| CO-11 | Diagnosis does not match the procedure | Resubmit with the corrected diagnosis | P2 | 30 |
| CO-50 | Not a medical necessity in the payer's view | Appeal with clinical notes | P1 | 60 |
| CO-109 | Not covered by this payer | Resubmit to the correct payer | P2 | 30 |
| CO-27 | Coverage ended before the date of service | Patient responsibility after a coverage check | P2 | 30 |
| CO-22 | Another payer may be responsible | Human review: check coordination of benefits | P2 | 20 |
| CO-151 | Payer paid fewer units than billed | Appeal with documentation for the units | P2 | 45 |
| CO-23 | Payer says the information does not support this many services | Appeal with notes supporting the units | P2 | 45 |
| CO-4 | Procedure code does not match the modifier | Resubmit with the corrected modifier | P2 | 30 |
| CO-181 | Procedure code invalid on the date of service | Resubmit with the corrected code | P2 | 30 |
| CO-6 | Code does not match the patient's age | Resubmit with the corrected code | P2 | 30 |
| CO-119 | Benefit maximum reached | Patient responsibility for the balance | P3 | 30 |
| PR-1 | Deductible | Patient responsibility | P4 | 30 |
| PR-96 | Non-covered charge under the plan | Patient responsibility per the benefit letter | P4 | 30 |
| PR-204 | Service not covered under this plan | Patient responsibility per the benefit letter | P4 | 30 |

Four payer overrides ship with it, to show that the same national code can mean something
different under a contract:

| Payer | Code | What changes |
| --- | --- | --- |
| Bluepine Assurance | CO-197 | Human review instead of appeal: they want the retro authorization requested in their portal first. Deadline 20 days. |
| Bluepine Assurance | CO-16 | Same action, but their corrected-claim window is 15 days. |
| Northwind Health Plan | CO-29 | Deadline 20 days, reason names their 90-day filing limit from date of service. |
| Northwind Health Plan | CO-45 | Priority P3 instead of P4, because their contract review is contested often. |
| MediCore Health | PR-1 | Human review instead of patient billing: their deductible accumulators are often stale. |
| Summit Care Network | CO-97 | Appeal instead of review: they pay separately when modifier 59 is supported. |

Anything not in the table goes to human review with the reason "CARC XX-999 is not in the rule
table. Route to review rather than guess an action." A blank CARC does the same. Both are also
listed on the exceptions sheet.

## Adding a rule without touching code

Open `config/rules.yaml`, add one block under `carc_rules`, save, run again. That is the whole
change:

```yaml
  CO-109:
    action: resubmit
    priority: P2
    deadline_days: 30
    reason: "Claim is not covered by this payer. Check eligibility and resubmit to the correct payer."
```

A payer-specific version goes under `payer_overrides`, and only the fields it names change:

```yaml
payer_overrides:
  Redwood Mutual:
    CO-29:
      deadline_days: 25
      reason: "Redwood Mutual allows 100 days from date of service. Appeal with the clearinghouse acceptance report."
```

The engine validates the file on every run. An unknown action, an unknown priority, a deadline
of zero or a rule with no reason stops the run with a clear message instead of half-applying a
bad rule set. `docs/EXPLAINER.md` walks through it with the Tamil meaning under each step.

## Run it

Prerequisites: Python 3.10 or newer.

```bash
pip install -r requirements.txt

# 1. make the synthetic denial export (60 rows, deterministic)
python scripts/make_denial_export.py

# 2. classify it
python -m src.main

# 3. reconcile the output against the export
python scripts/verify_output.py
```

Useful flags:

| Flag | What it does |
| --- | --- |
| `--limit 10` | Classify only the first ten rows, for a demo. |
| `--rules PATH` | Use another rule file, for example a draft rule set. |
| `--input PATH` | Read another denial export. |
| `--output-dir PATH` | Write the workbook somewhere else. |
| `--log-dir PATH` | Write the logs somewhere else. |

Exit code is 0 when every row was classified and nothing went to the exceptions sheet, 1 when
the run finished but at least one row needs a person, and 2 when the run could not start (bad
config, missing file, unusable rule file). A scheduler can act on that: 2 is an alert, 1 is
normal work, 0 is a clean day.

## Architecture in five lines

1. `src/main.py` - the run: load config, load rules, read the export, classify row by row, write, report.
2. `src/rules_engine.py` - lookup, escalation and deadline. It knows how to apply a rule, not what a code means.
3. `src/denial_export.py` - reads the Excel export and turns each row into a `DenialRow`, with data errors kept on the row.
4. `src/worklist.py` - writes the three sheets and works out the summary from the rows themselves.
5. `src/config.py` + `config/config.ini` + `config/rules.yaml` - paths and run settings in one file, business rules in the other.

```
main.py
 load_config()      config.ini: paths, run settings, logging
 RulesEngine(rules) rules.yaml: validated once, then read-only
 read_export()      every row parsed; data errors kept, not swallowed
 classify(row)      payer override -> national rule -> action, priority, deadline, queue
                    then aging and value escalation
 write_worklist()   Action Worklist + Summary + Exceptions
```

## What is in the repository

```
denial-worklist-classifier/
├── config/
│   ├── config.ini            paths, run settings, logging
│   └── rules.yaml            the rule table, payer overrides, aging and value rules
├── src/                      the classifier (see above)
├── scripts/
│   ├── make_denial_export.py generates the synthetic export
│   └── verify_output.py      reconciles the workbook against the export
├── tests/                    rules engine, rule validation, export parsing, workbook
├── data/
│   ├── input/                60-row synthetic denial export
│   └── output/               the action worklist (generated)
├── docs/EXPLAINER.md         study guide: English with Tamil under each step, 10 Q&A
└── evidence/                 run log, filled workbook, screenshots, verify output
```

## Evidence that it runs

From the run on 21 December 2026 against the synthetic 60-row export.

| File | What it shows |
| --- | --- |
| `evidence/run.log` | The run line by line: rule loaded, then one line per claim with action, priority, queue, deadline and the rule that fired. |
| `evidence/run_console.txt` | The console summary: 57 classified, 14 resubmit, 16 appeal, 10 patient responsibility, 17 human review, 8 exceptions, $158,375.98 open balance, 0.04 s. |
| `evidence/denial_action_worklist.xlsx` | The workbook: Action Worklist, Summary and Exceptions sheets. |
| `evidence/worklist_screenshot.png` | The worklist sheet as it prints: priority colouring, deadline dates, queues. |
| `evidence/summary_screenshot.png` | The Summary sheet: counts and dollars by action, priority and queue. |
| `evidence/verify_output.txt` | `scripts/verify_output.py`: 7 of 7 checks passed. |

What the run produced: 60 rows in, 57 classified, 8 exceptions (3 data errors and 5 rows with a
missing or unknown code), 10 rows escalated by age or value, 17 at P1, and $158,375.98 of open
balance sorted into four queues.

## Failure and unclassified handling

| Situation | What happens | Where it shows |
| --- | --- | --- |
| Blank claim ID, unreadable date, blank or non-numeric billed amount | Not classified. Written to the exceptions sheet with the export row number and the exact problem. | Exceptions, `data_error` |
| Blank CARC | Human review with a note to get the code from the payer. Also listed as an exception. | Worklist + Exceptions, `missing_carc` |
| CARC not in the rule table | Human review, never a guessed action. Also listed as an exception. | Worklist + Exceptions, `unknown_carc` |
| Days since denial missing | Classified normally, with the note that the aging rule was not applied. | Reason text |
| Unknown payer | National rule applies; only known payer overrides are used. | `Rule Applied` column |
| Rule file broken (bad action, bad priority, zero deadline, no reason) | The run stops before classifying anything, with the section and the problem named. | Exit code 2, log |

## Tests

```bash
python -m pytest tests -q          # 75 tests
python scripts/verify_output.py    # reconcile the workbook against the export
```

The rules engine tests cover every configured code, the unknown-code and blank-code paths, the
aging cases at 89, 91, 100 and 130 days, the value escalation, payer overrides, the RARC note,
the deadline calculation and the bucket mapping. The workbook tests build a small export, run
the engine and read the written file back: sheets, columns, counts, dollars and exceptions.

## Demo outline (1 to 2 minutes)

| Time | Shot |
| --- | --- |
| 0:00 - 0:15 | The problem: a denial export every morning, each row read by hand, the wrong code means the claim ages out of the filing window. |
| 0:15 - 0:35 | The export: 60 rows, CARC and RARC columns, a remark nobody has time to read. Point at CO-29 and CO-45: one is urgent, one is a write-off. |
| 0:35 - 1:00 | `python -m src.main`. Show the log line per claim, then open the Action Worklist: action, reason, priority, deadline, queue. |
| 1:00 - 1:20 | The Summary sheet: dollars by action and the P1 pile. Then the Exceptions sheet: an unknown code and a blank claim ID, both kept out of the guesswork. |
| 1:20 - 1:35 | Change one rule in `config/rules.yaml` in front of the camera, run again, show the action change. That is the point of the design. |

## What I would change for a real payer contract

- **A versioned rule table per payer, signed off by the RCM lead.** The YAML stays, but every
  change gets a date, an owner and a reason, and the run records which version it used.
- **Regression cases per rule.** A golden set of claims per payer, checked on every rule change,
  so a deadline edit cannot quietly move 200 claims.
- **Timely filing from the contract, not a constant.** Some payers count from the date of
  service, some from the remittance date, some pause for a retro authorization request. That
  belongs in the rule entry, not in the engine.
- **Appeal address, portal and template per payer**, so the worklist hands the analyst the
  letter, not just the word "appeal".
- **A real database and a queue instead of Excel**, so two analysts cannot work the same claim
  and a run survives a machine restart.
- **Masked logging and encrypted storage**, because a denial export carries PHI.
- **An audit trail per claim**: which rule version decided, when, and who overrode it. An
  override is the most valuable signal for improving the rules.
- **A weekly report on override rate per rule.** A rule that gets overridden a lot is wrong,
  and that is how the table improves.

## Documents

- `docs/EXPLAINER.md` - how the engine works, why the rules live in config, how to add a payer
  rule, what changes for a real contract, and ten interview questions with answers, with the
  Tamil meaning under each step.

## License

MIT.
