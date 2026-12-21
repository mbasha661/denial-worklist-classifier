# Explainer: the denial worklist classifier, step by step

This document is for studying, not for reading once. Each step says what the program does, why
it was built that way, and what to say about it in an interview. Under each step there is a
short Tamil meaning, so you can read the idea in English and then say it in your own words.

Read it in this order: Steps 1 to 8 give you the story, Step 9 gives you the interview answers.

---

## Step 1 - The one-minute story

**English.** Every morning the payer sends a denial file: claim number, payer, amounts, the
denial code (CARC), a remark code (RARC) and a paragraph of payer text. An analyst reads each
row, decides whether to resubmit, appeal, bill the patient or send it to coding, then writes
that decision and a deadline into a worklist. It takes about forty seconds a claim, and the
same claim is sometimes worked twice because two people read the same row differently.

I built a Python program that does the first pass. It reads the same export, looks each denial
code up in a rule table, and writes a worklist where every claim has an action, a reason in
plain English, a priority, a deadline date and a queue. Anything it cannot answer, an unknown
code or a broken row, goes to a person with a note, never to a guess. Sixty claims take under
a tenth of a second, and the rules are in a config file the team can edit without me.

**தமிழ்:** தினமும் காலையில் payer denial file அனுப்புவாங்க: claim number, தொகை, denial code
(CARC), RARC, payer remark. ஒரு analyst ஒவ்வொரு row-ஐயும் படித்து, resubmit-ஆ, appeal-ஆ,
patient-க்கு bill-ஆ, coding-க்கு அனுப்பலாமா என்று முடிவு எடுத்து, deadline-உடன் worklist-ல
எழுதுவார். ஒரு claim-க்கு நாற்பது வினாடி. நான் ஒரு Python program எழுதியிருக்கேன்: அதே
export-ஐ படித்து, rule table-ல code-ஐ பார்த்து, ஒவ்வொரு claim-க்கும் action, காரணம்,
priority, deadline, queue எழுதும். புரியாத code-ஐ யூகிக்காமல் மனிதருக்கு அனுப்பும். 60
claim-க்கு பத்தில் ஒரு வினாடி.

---

## Step 2 - What the program does, end to end

**English.** The order matters, and this is the order to say it in:

1. Read `config/config.ini`: where the export is, where the output goes, where the logs go.
2. Read `config/rules.yaml` and validate it. A bad action, a bad priority, a zero deadline or a
   rule with no reason stops the run here, before any claim is touched.
3. Read the export. For every row, parse the claim ID, payer, dates and amounts. If a value
   cannot be read, keep the problem on the row; do not fill it in.
4. For each row: if it has a data error, send it to the exceptions list and move on. If not,
   classify it.
5. Classification: find the rule (payer override first, then the national rule, then the
   unclassified rule), take the action, the reason and the priority, add the RARC note, apply
   the aging and value escalation, work out the deadline date and the queue.
6. Write the workbook: Action Worklist, Summary, Exceptions.
7. Print the run summary and set the exit code: 0 clean, 1 rows need a person, 2 the run could
   not start.

**தமிழ்:** முதலில் config-ஐ படிக்கும். அடுத்து rule file-ஐ படித்து சரிபார்க்கும்; தப்பான rule
இருந்தா claim-ஐ தொடாமலே நிற்கும். அதன் பிறகு export-ஐ படிக்கும்; படிக்க முடியாத value-ஐ
யூகிக்காமல் row-லயே குறி வைக்கும். ஒவ்வொரு row-க்கும்: data error இருந்தா exception-க்கு
அனுப்பும், இல்லனா classify பண்ணும். Classify-ல முதல்ல payer override, அப்புறம் national
rule, அப்புறம் unclassified rule. Action, காரணம், priority எடுத்து, RARC note சேர்த்து,
வயது மற்றும் தொகை rule-ஐ அடுத்து, deadline-உம் queue-உம் கணக்கிடும். கடைசியா மூணு sheet
workbook எழுதி, summary print பண்ணி, exit code கொடுக்கும்.

---

## Step 3 - How the rules engine works

**English.** The engine is one function, `RulesEngine.classify(row, run_date)`, and it does
four things in a fixed order. Nothing else in the program decides anything.

1. **Find the rule.** Look the CARC up in the payer's overrides first. If the payer has an
   entry for that code, use it. If not, use the national entry. If neither exists, use the
   `unclassified.unknown_code` rule. A blank CARC uses `unclassified.missing_code`. The rule
   that fired is written into the row as `Rule Applied`, for example
   `payer_overrides.Bluepine Assurance.CO-197` or `carc_rules.CO-16`.
2. **Fill the decision.** Action, priority and reason come from the rule. The deadline is the
   rule's own `deadline_days`, or the action's default if the rule does not name one. The queue
   comes from the action, so a queue name is never typed twice.
3. **Add the RARC note.** A RARC does not change the action. It adds the payer's own wording to
   the reason, so the analyst reads the payer's words, not a paraphrase.
4. **Escalate.** Aging first: 90 days or more moves the priority up one level; 120 days or more
   jumps straight to P1 with a note for the AR lead. Then value: an open balance of $5,000 or
   more moves a P3 or P4 up one level, and leaves a P1 or P2 where it is. Every escalation adds
   a sentence to the reason, so the reader can see why the priority is what it is.

The engine is a pure function of the row, the rule file and the run date. It does not read
files, write files or look at the clock. That is why it can be tested with a hundred cases in
half a second, and why the same row always gets the same answer.

**தமிழ்:** Engine-ல ஒரே function: `classify(row, run_date)`. அது நாலு வேலை செய்யும், வரிசை
மாறாது. (1) Rule-ஐ தேடும்: முதல்ல payer override, இல்லனா national rule, இல்லனா
unclassified. எந்த rule வேலை செய்தது என்று `Rule Applied` column-ல எழுதும். (2) Action,
priority, காரணம் rule-ல இருந்து எடுக்கும்; deadline rule-ல சொல்லலைனா action-ன் default.
Queue action-ல இருந்து வரும். (3) RARC note காரணத்துல சேரும், action மாறாது. (4) Escalate
பண்ணும்: 90 நாள் ஆனா ஒரு level மேல, 120 நாள் ஆனா நேரா P1, $5,000-க்கு மேல open balance
இருந்தா P3/P4 ஒரு level மேல. ஒவ்வொரு escalation-க்கும் காரணத்துல ஒரு வாக்கியம் சேரும்.

---

## Step 4 - Why the rules live in a config file, not in the code

**English.** Five reasons, and the first one is the business reason.

- **The person who knows the rule is not the person who writes Python.** A senior AR analyst
  knows that Bluepine wants a portal authorization request before an appeal. She should be able
  to change that in a YAML block, not raise a ticket and wait for a release.
- **The rule table is a policy document.** When a payer contract is renegotiated, the change is
  a line in a file with a date and a diff, which is exactly what an audit needs. Buried in
  `if code == "CO-197"` it is invisible.
- **One engine, many rule sets.** The same code runs with a draft rule file, a payer-specific
  file or last quarter's file, and the output can be compared. That is how you prove a rule
  change is safe.
- **The rules can be tested as data.** The tests read the real `config/rules.yaml`, so a typo in
  a priority is caught before a claim is misrouted.
- **The same table fits the UiPath bot.** A decision table in Orchestrator or a config sheet in
  the REFramework build is the same idea in another tool, so the two projects describe one
  policy, not two.

What stays in code: the shape of a decision (action, priority, reason, deadline, queue), the
lookup order, and the escalation mechanics. What moves to config: every fact about a payer.

**தமிழ்:** ஐந்து காரணம். (1) Rule தெரிந்தவர் Python எழுதுபவர் இல்லை; அவர் YAML-ல மாற்ற
வேண்டும், release-க்கு காத்திருக்கக் கூடாது. (2) Rule table ஒரு policy document; contract
மாறும்போது file-ல ஒரு வரி மாறும், audit-க்கு அதுதான் தேவை. (3) ஒரே engine, பல rule file:
draft, payer-specific, பழைய quarter; மூணையும் ஒப்பிட்டு பாதுகாப்பா என்று பார்க்கலாம்.
(4) Rule-ஐ data-ஆ test பண்ணலாம்; தப்பான priority test-லயே தெரியும். (5) அதே table UiPath
REFramework-க்கும் பொருந்தும்.

---

## Step 5 - How to add a new payer rule without touching code

**English.** This is the procedure to say out loud in an interview, because it shows you can
hand the tool to a team.

1. Open `config/rules.yaml`.
2. Find `payer_overrides`. If the payer is not there, add the payer name at the same indent as
   the others.
3. Add the CARC code under the payer, and only the fields that change: `action`, `priority`,
   `deadline_days`, `reason`.
4. Save the file. Nothing else changes; the national rule still fills every field the override
   does not name.
5. Run `python -m pytest tests -q`. The rule file is validated by the tests, so a wrong action
   or priority fails here.
6. Run `python -m src.main` and open the Summary sheet. The `Rule Applied` column shows
   `payer_overrides.<Payer>.<Code>` on the rows the new rule touched, and the counts move by the
   number you expect.

A worked example, adding a rule for a payer who allows 25 days instead of 15 on CO-29:

```yaml
payer_overrides:
  Redwood Mutual:
    CO-29:
      deadline_days: 25
      reason: "Redwood Mutual allows 100 days from date of service. Appeal with the clearinghouse acceptance report."
```

To retire a rule, delete the block. To change a national rule for everyone, edit `carc_rules`.
There is no code path to forget, because there is no code path.

**தமிழ்:** `rules.yaml`-ஐ திற. `payer_overrides`-ல payer பேர் இல்லனா சேர். அந்த payer-க்கு
கீழ code-ஐ சேர்த்து, மாற்ற வேண்டிய field-ஐ மட்டும் எழுது (action, priority, deadline_days,
reason). Save பண்ணு. மீதி field national rule-ல இருந்து வரும். `pytest` ஓட்டு; rule file
சரியா என்று test பார்த்துடும். `python -m src.main` ஓட்டி Summary-ல count மாறியதை பாரு.
Rule-ஐ நிறுத்தணும்னா block-ஐ delete பண்ணு. Code-ல எதுவும் மாற்ற வேண்டியதில்லை.

---

## Step 6 - The aging rule and the value rule, with numbers

**English.** A denial has a filing window. CO-29 means the window may already have closed, so
age is the risk. The rules file says:

- 90 days or more since the denial: move up one priority (P3 becomes P2, P2 becomes P1).
- 120 days or more: go straight to P1 and add "appeal filing window at risk, send to the AR
  lead" to the reason.
- Open balance of $5,000 or more: move a P3 or P4 up one level, and add the amount to the
  reason. A P1 or P2 does not move, because it is already being worked today.

A worked example from the run: CLM-2026-10008 is CO-16, a P2 rule, 104 days old, $642.52 open.
The aging rule lifts it to P1 and the reason ends "Aged 104 days since denial, priority
escalated." CLM-2026-10030 is CO-97, a P3 rule, with a $6,108.53 open balance. The value rule
lifts it to P2 and the reason ends with the amount.

The thresholds are in the same file, so a team that wants 60 days instead of 90 changes one
number. The tests pin the boundary at 89 and 91 days, so the change cannot break the rule
silently.

**தமிழ்:** Denial-க்கு filing window இருக்கு; CO-29 என்றால் window மூடியிருக்கலாம், அதனால்
வயது முக்கியம். 90 நாள் ஆனா ஒரு level மேல; 120 நாள் ஆனா நேரா P1, AR lead-க்கு note.
$5,000-க்கு மேல open balance இருந்தா P3/P4 ஒரு level மேல, தொகை காரணத்துல சேரும்; P1/P2
நகராது. உதாரணம்: 104 நாள் பழைய CO-16 P2 → P1. Threshold-ஐ அதே file-ல மாற்றலாம்; test
89/91 நாளை பிடித்து வைத்திருக்கு.

---

## Step 7 - What I would change for a real payer contract

**English.** The demo runs on invented data and a rule table I wrote. A real contract changes
five things:

1. **Filing windows come from the contract, not a constant.** Some payers count from the date
   of service, some from the remittance date, some pause while a retro authorization is
   pending. That belongs in the rule entry, and the deadline calculation reads it.
2. **A rule pack per payer, versioned and approved.** The YAML stays, but every change gets an
   owner, a date and a reason, and the run records which version it used. An RCM lead signs off
   before it goes live.
3. **Regression cases per rule.** A golden set of claims for each payer, checked on every rule
   change, so a deadline edit cannot quietly move two hundred claims.
4. **An override report.** When an analyst changes a suggested action, that is the signal that
   the rule is wrong. Override rate per rule is the metric that improves the table.
5. **PHI handling.** A denial export carries patient data: masked logging, encrypted storage, a
   named bot account, and the payer's written position on automated processing.

Then the plumbing: a database and a queue instead of Excel, an audit trail per claim, and an
alert when the exception rate crosses a threshold.

**தமிழ்:** Demo-ல data-வும் rule table-உம் நான் எழுதினது. உண்மையான contract-ல ஐந்து விஷயம்
மாறும்: (1) filing window contract-ல இருந்து வரணும், மாறிலியா இருக்கக் கூடாது; (2) payer-க்கு
ஒரு versioned rule pack, RCM lead approval; (3) rule-க்கு regression cases, மாற்றம் பண்ணும்போது
golden claims சரிபார்ப்பு; (4) analyst override report, எந்த rule தப்போ அதுதான் அறிகுறி;
(5) PHI: masked log, encrypted storage, bot account, payer-ன் எழுத்துப்பூர்வ அனுமதி. அப்புறம்
Excel-க்கு பதிலா database-உம் queue-உம்.

---

## Step 8 - How this maps to the UiPath REFramework denial bot

**English.** The Python project is the spec for the UiPath build, item by item:

| Here (Python) | There (UiPath REFramework) |
| --- | --- |
| `denial_export.xlsx` read in `src/denial_export.py` | Dispatcher reads the export and adds one queue item per claim |
| `RulesEngine.classify` | Performer's decision logic, or a Decision activity reading the same table |
| `config/rules.yaml` | A config asset, a Data Service table, or a config workbook on the queue |
| `Exceptions` sheet, `data_error` | Business rule exception, no retry |
| Unreadable file or broken rule file | System exception, retried by the framework, then Orchestrator alert |
| `logs/<run>.jsonl` with the run ID | Orchestrator logs plus a per-item log line |
| `Summary` sheet | Queue statistics and a daily report |
| Exit code 1 | Queue left with failed items for the AR lead |

The point to say: the rules are the same policy in both tools, and the exception split is the
same, business versus system. That is what makes the two projects one skill instead of two
demos.

**தமிழ்:** Python project-தான் UiPath build-க்கு spec. Dispatcher export-ஐ படித்து ஒவ்வொரு
claim-க்கும் queue item போடும்; performer rule table-ஐ படித்து முடிவு எடுக்கும்;
`rules.yaml`-க்கு பதிலா Orchestrator asset அல்லது Data Service table. data error = business
rule exception (retry இல்லை), file/rule பிழை = system exception (framework retry பண்ணும்).
Log, summary, exit code எல்லாம் அதே அர்த்தம்.

---

## Step 9 - Ten interview questions, with answers in my voice

**1. Walk me through this project.**
"This is a denial classifier. The payer sends a denial file, each row has a CARC code, and an
analyst has to decide resubmit, appeal, patient responsibility or review. I built the first
pass in Python: it reads the export, looks each code up in a rule table, and writes a worklist
with the action, the reason, a priority, a deadline and a queue. Anything it can't answer goes
to a person. The rules are in a config file, so my team can change them without me."

**2. Why keep the rules in a config file instead of writing if-else in Python?**
"Because the rules change and the code doesn't. In my AR work the payer rules change with every
contract, and the person who knows the rule is the senior analyst, not a developer. In YAML she
changes one block and runs it again. It's also auditable: the rule change is a line in git with
a date, and the workbook records which rule fired on each claim."

**3. How would a new payer rule get added?**
"Open rules.yaml, go to payer_overrides, add the payer and the code, write only the fields that
change, save, run the tests, run the job. The national rule still fills everything the override
doesn't name. If the tests fail, the rule file is wrong and nothing gets classified."

**4. What happens when you get a code you have never seen?**
"It goes to human review with the reason 'CARC CO-999 is not in the rule table', and it also
lands on the exceptions sheet with the row number. I don't want the program guessing an action
on a code I haven't agreed with the team. A blank code is the same path."

**5. Why escalate on age?**
"Because a denial has a filing window. A CO-29 is already telling you the window may be closed,
and every day after that makes the appeal weaker. Over 90 days I move the priority up one
level, over 120 it goes straight to P1 with a note to the AR lead. It's a simple rule but it's
the one that stops money ageing out."

**6. How do you know the rules are right?**
"Three ways. Unit tests on the engine: every configured code, the unknown and blank paths, the
aging boundaries at 89 and 91 days, the payer overrides. A verify script that reconciles the
workbook: every claim accounted for once, every row complete, the summary adding up to the
rows. And in real life, an override report: if analysts keep changing a suggested action, that
rule is wrong."

**7. Why not machine learning for this?**
"Because a denial code is a rule, not a pattern to discover. If CO-197 means no authorization,
the answer should be the same every time, and I have to be able to show a payer or an auditor
why the claim went to appeal. ML is worth it later for predicting which appeals will win, or
reading the free-text remark when the code is missing. The deterministic part should stay
deterministic."

**8. How would you run this in a real team?**
"Scheduled, once or twice a day, reading the export from a shared folder or a database. A
versioned rule file per payer with an owner and a sign-off. The exceptions sheet goes to a
named person, not to a shared inbox. And I'd move the worklist into a database with a queue so
two analysts can't work the same claim."

**9. How does this relate to the UiPath bot?**
"Same process, same rule table, different tool. In UiPath the dispatcher puts each claim in an
Orchestrator queue and the performer decides with the same rules; a data error is a business
rule exception with no retry, a broken file is a system exception the framework retries. I
built both so I can say I know the process and both ways of automating it."

**10. What was the hardest part, and what would you do differently?**
"The hardest part wasn't the code, it was deciding what to do with the rows that don't fit.
Every rule table has holes, and the temptation is to default to resubmit. I made the holes
explicit instead: unclassified goes to review, data errors never get classified. If I did it
again I'd start from the payer contracts rather than a national code list, because that's where
the real deadlines are."

---

### Words to use, and words to avoid

**Use:** denial, CARC, RARC, filing window, timely filing, corrected claim, appeal, patient
responsibility, write-off, queue, worklist, rule table, business rule exception, open balance.

**Avoid:** "AI" for a rules engine, "automatically fixes", "100% accurate". Say what the
program decides, what it refuses to decide, and who checks it.
