# 1. Compile criteria into checks; never let the model decide eligibility

## Status
Accepted

## Context
Asking an LLM "is this patient eligible for this trial?" gives a fluent answer that cannot be audited. Lab windows, unit conversions and medication timing are exactly where those answers go wrong, and a coordinator cannot see why.

## Decision
- Each criterion is compiled once per trial into a typed check (age, lab, condition, medication or free text). The compiler is either the rule set or the LLM; LLM output is validated against the schema and the vocabulary, and anything else is demoted to free text.
- Checks run deterministically against the chart.
- The LLM's only other role is reading notes for free-text criteria, and its answer must come with a verbatim quote.

## Consequences
- Every decision can be traced to a compiled check and a piece of evidence.
- Unfamiliar phrasing becomes free text, so it leads to "unknown", never a wrong "met". A test covers this.
