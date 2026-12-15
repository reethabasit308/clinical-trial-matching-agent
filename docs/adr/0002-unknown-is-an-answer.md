# 2. Unknown is an answer, and "no evidence" is not a lead

## Status
Accepted

## Context
Treating a missing value as "not met" silently excludes patients whose labs are simply out of date. Treating it as "met" sends coordinators chasing patients who never fit. And when nothing but age links a patient to a trial (for example, no BMI on file for an obesity study), the lead is not worth anyone's time.

## Decision
Each criterion is True, False or unknown. Unknown always says what to obtain: a current result, or a question for the patient or care team.

The trial decision follows from the criteria:

| Decision | When |
|---|---|
| `ineligible` | Any blocking criterion |
| `no_evidence` | No inclusion criterion other than age is positively met |
| `needs_review` | Otherwise, if any criterion is unknown; the unknowns are the list to verify |
| `eligible` | All criteria determined and none blocking |

## Consequences
- The shortlist holds only `eligible` and `needs_review` trials.
- A `needs_review` trial cannot go straight to "contact": the coordinator must choose "verify first". This is enforced before the paused graph is resumed.
