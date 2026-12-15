# clinical-trial-matching-agent

A LangGraph agent that finds clinical trials a patient may qualify for. For each trial it:
1. compiles the eligibility text into checks;
2. runs those checks against the chart, with evidence for each one;
3. tells the coordinator what is blocking and what still needs verifying.

A person decides what happens next. The agent never contacts or enrolls anyone.

## Why not just ask an LLM?

"Is this patient eligible?" asked of an LLM gets a fluent answer that nobody can audit. The errors fall exactly where trials are strict:
- an HbA1c reported in mmol/mol;
- an eGFR from eight months ago when the criterion says 180 days;
- an SGLT2 inhibitor stopped seven weeks ago against a six-month washout;
- "denies pregnancy" read as a mention of pregnancy.

Here the model never decides eligibility. Criteria are compiled into typed checks, the checks run deterministically, and the LLM only reads notes, with a verbatim quote required.

```
retrieve ─► assess (one branch per trial, in parallel) ─► rank ─► coordinator ─► decisions
  hard filters: recruiting, site ≤ 120 mi, sex                    (interrupt)
  BM25 + hashed vectors, RRF, query from the coded problem list
```

## Criteria → checks

| Criterion text | Compiled check |
|---|---|
| `HbA1c between 7.0% and 10.5% within the last 90 days` | lab hba1c between 7.0–10.5 %, window 90 d |
| `Stable metformin dose for at least 3 months` | medication metformin current, ≥ 90 d |
| `Treatment with an SGLT2 inhibitor in the past 6 months` | medication sglt2 inhibitor within 180 d |
| `Diagnosis of chronic kidney disease stage 3 or 4` | condition, ICD-10 N18.3* / N18.4* |
| `Pregnant or breastfeeding` | free text, checked against notes with a quote |

- **Rule compiler.** Covers registry-style phrasing.
- **LLM compiler** (`TRIAL_LLM=anthropic|openai`, default model `claude-opus-5-5`). Used only for criteria the rules leave as free text. Its output must fit the same schema and vocabulary; a lab, condition or drug class outside the vocabulary is demoted to free text.
- **Unfamiliar wording** therefore leads to "unknown", never to a wrong "met".

## Decisions

Each check is True, False or unknown, with evidence: the resource id and value (converted units shown), or the quoted sentence from a note. Unknown always says what to do: "no egfr within 180 days; latest is 2026-01-10: order or obtain a current result".

| Trial decision | When |
|---|---|
| `ineligible` | An exclusion holds or an inclusion fails (listed as blocking) |
| `no_evidence` | Nothing but age links the patient to the trial |
| `needs_review` | Not blocked, with unknowns to verify |
| `eligible` | Every criterion determined, none blocking |

**Coordinator step.** The coordinator sees the shortlist (`eligible` and `needs_review`) and chooses `contact`, `verify_first` or `not_suitable` (which needs a reason). A `needs_review` trial cannot go straight to `contact`. Decisions are validated *before* the paused graph is resumed. A node that rejects a decision would keep the rejected answer as its resume value, and a test covers this.

## Evaluation

```bash
pip install -e ".[dev]"
trialmatch compile      # every trial's compiled checks
trialmatch match 2      # one synthetic patient, ranked with blocking and to-verify lists
trialmatch eval         # against evals/baseline.json
trialmatch serve        # :8780
```

**How the labels are made.** The labels come from `trialmatch.reference`, a separate implementation that shares no code with the matcher. It reads the patient's ground-truth facts and hand-written annotations of every criterion (`evals/annotations.yaml`).

**The cohort.** 64 synthetic patients across diabetes, diabetic kidney disease, heart failure, obesity, hypertension, atrial fibrillation and COPD. The hard cases are built in:
- HbA1c in mmol/mol, UACR in mg/mmol, NT-proBNP in ng/L;
- labs outside the window;
- metformin started 40 days ago;
- an SGLT2 inhibitor stopped 50 days ago;
- negated and absent note facts.

| Metric (offline compiler and reviewer) | Value |
|---|---|
| Compiler field accuracy vs annotations | 1.00 |
| Criterion accuracy (2,752 checks, True/False/unknown) | 1.00 |
| Unknowns correctly left unknown | 1.00 |
| Trial decision accuracy | 1.00 |
| Screening precision / recall (24 trials worth screening) | 1.00 / 1.00 |
| Retrieval recall@4 | 1.00 |

**What the 1.00s show, and what they don't.** They show the pipeline handles the hard cases above correctly, and they are a regression gate. They do not show that the rule compiler generalises: it was written for this corpus's phrasing. Real registry text needs the LLM compiler, which the manual `eval-model` CI job evaluates against the same reference.

Getting to these numbers found two real problems, both now fixed:
- **Retrieval.** Hashed vectors alone pulled in unrelated trials, so a term overlap is now required.
- **Decisions.** "Needs review" covered trials where nothing but age matched, so the `no_evidence` decision was added.

## API

| Method | Path | |
|---|---|---|
| POST | `/matches` | Run a match for a chart (FHIR-lite JSON). Returns candidates, assessments, and whether it is waiting for the coordinator. |
| GET | `/matches/{id}` | Current state of a match. |
| POST | `/matches/{id}/decisions` | `{nct_id: {decision, reason?}}`. Rejected with 422 when invalid; the match stays waiting. |
| GET | `/trials/{nct_id}/criteria` | The compiled checks for a trial. |

## Layout

```
src/trialmatch/
  vocab.py      labs (LOINC, units, conversions), condition value sets (ICD-10), drug classes
  criteria.py   criterion schema, rule compiler, vocabulary validation
  llm.py        Anthropic / OpenAI structured-output compiler and note reviewer (optional)
  record.py     chart access
  notes.py      quote-required note review with negation
  assess.py     checks, evidence, trial decisions
  retrieve.py   filters + BM25 + hashed vectors + RRF
  graph.py      LangGraph workflow, coordinator interrupt, decision validation
  synth.py      ground-truth facts and rendered charts
  reference.py  independent labeller
  evaluate.py   metrics and regression gate
corpus/trials/  8 synthetic trials (see corpus/NOTICE.txt)
evals/          annotations.yaml, baseline.json
docs/adr/       design decisions
```

All trials and patients are synthetic and are not clinical guidance.
