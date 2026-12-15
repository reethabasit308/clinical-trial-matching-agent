# 3. Evaluate against an independent reference, not against the matcher's own logic

## Status
Accepted

## Context
Scoring a matcher with labels produced by the same code is circular. Hand-labelling thousands of criterion checks is not practical.

## Decision
- The simulator generates ground-truth facts: canonical values, true note facts, medication periods.
- `trialmatch.reference` labels each criterion from those facts using hand-written annotations of every criterion. It shares no code with the compiler, the chart reader, the unit conversions or the note reviewer.
- The evaluation compares:
  - compiled criteria with the annotations;
  - each checked value with the reference label;
  - trial decisions and the screening shortlist;
  - retrieval recall.
- CI fails if any metric drops below `evals/baseline.json`.

## Consequences
- The synthetic cohort is built to contain the hard cases: mmol/mol HbA1c, UACR in mg/mmol, stale labs, recently stopped drugs, negated notes.
- Perfect agreement here shows the pipeline is correct on those cases. It does not show generalisation to real registry text.
- The manual `eval-model` CI job runs the same evaluation with the LLM compiler and reviewer.
