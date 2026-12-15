"""Compile eligibility text into checkable criteria.

Each criterion becomes one of: age, lab, condition, medication, or free_text
(checked against notes). The rule compiler handles the phrasing found in
structured registries; an LLM compiler (``llm.LLMCompiler``) handles the rest
and its output is validated against the same schema and vocabulary, so a
hallucinated lab or unit cannot slip through. Whatever neither recognises is
free text, never silently dropped.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from . import vocab

Kind = Literal["age", "lab", "condition", "medication", "free_text"]


class Criterion(BaseModel):
    text: str
    section: Literal["inclusion", "exclusion"]
    kind: Kind
    subject: str | None = None           # lab key, condition name, medication class
    op: Literal[">=", ">", "<=", "<", "between", "present", "current", "within"] | None = None
    low: float | None = None
    high: float | None = None
    unit: str | None = None
    window_days: int | None = None       # how recent the evidence must be
    min_duration_days: int | None = None # medication taken for at least this long
    compiled_by: str = "rules"

    def key(self) -> tuple:
        return (self.kind, self.subject, self.op, self.low, self.high, self.window_days, self.min_duration_days)


class TrialCriteria(BaseModel):
    nct_id: str
    criteria: list[Criterion] = Field(default_factory=list)


OPS = {"≥": ">=", ">=": ">=", ">": ">", "≤": "<=", "<=": "<=", "<": "<"}
NUM = r"(\d+(?:\.\d+)?)"
UNIT = r"\s*(%|mL/min/1\.73m2|mg/g|mg/mmol|mmol/L|mEq/L|pg/mL|ng/L|kg/m2|mmHg|U/L|IU/L|mmol/mol)?"
WINDOW = r"(?:\s+within the last (\d+) days)?$"
LAB_NAMES = "|".join(sorted({re.escape(a) for s in vocab.LABS.values() for a in s["aliases"]}, key=len, reverse=True))

PATTERNS: list[tuple[re.Pattern, callable]] = []


def rule(pattern: str):
    def deco(fn):
        PATTERNS.append((re.compile(pattern, re.IGNORECASE), fn))
        return fn
    return deco


@rule(r"^age " + NUM + r" to " + NUM + r" years$")
def _age_range(m, base):
    return {**base, "kind": "age", "op": "between", "low": float(m[1]), "high": float(m[2])}


@rule(r"^age (≥|>=|>|≤|<=|<) ?" + NUM + r" years$")
def _age_bound(m, base):
    return {**base, "kind": "age", "op": OPS[m[1]], "low": float(m[2])}


@rule(r"^(" + LAB_NAMES + r") between " + NUM + r"%? and " + NUM + UNIT + WINDOW)
def _lab_between(m, base):
    return {**base, "kind": "lab", "subject": vocab.lab_for(m[1]), "op": "between", "low": float(m[2]), "high": float(m[3]),
            "unit": m[4] or vocab.LABS[vocab.lab_for(m[1])]["unit"], "window_days": int(m[5]) if m[5] else None}


@rule(r"^(" + LAB_NAMES + r") (≥|>=|>|≤|<=|<) ?" + NUM + UNIT + WINDOW)
def _lab_bound(m, base):
    lab = vocab.lab_for(m[1])
    return {**base, "kind": "lab", "subject": lab, "op": OPS[m[2]], "low": float(m[3]), "unit": m[4] or vocab.LABS[lab]["unit"],
            "window_days": int(m[5]) if m[5] else None}


@rule(r"^(?:diagnosis of|history of|current) (" + "|".join(re.escape(c) for c in vocab.CONDITIONS) + r")$")
def _condition(m, base):
    return {**base, "kind": "condition", "subject": m[1].lower(), "op": "present"}


@rule(r"^stable (" + "|".join(vocab.MEDICATIONS) + r") dose for at least (\d+) months$")
def _med_stable(m, base):
    return {**base, "kind": "medication", "subject": m[1].lower(), "op": "current", "min_duration_days": int(m[2]) * 30}


@rule(r"^current (?:treatment with an? )?(" + "|".join(vocab.MEDICATIONS) + r")(?: therapy)?$")
def _med_current(m, base):
    return {**base, "kind": "medication", "subject": m[1].lower(), "op": "current"}


@rule(r"^treatment with an? (" + "|".join(vocab.MEDICATIONS) + r") in the past (\d+) months$")
def _med_within(m, base):
    return {**base, "kind": "medication", "subject": m[1].lower(), "op": "within", "window_days": int(m[2]) * 30}


def compile_text(text: str, section: str) -> Criterion:
    base = {"text": text, "section": section}
    clean = text.strip().rstrip(".")
    for pattern, fn in PATTERNS:
        m = pattern.match(clean)
        if m:
            return Criterion(**fn(m, base))
    return Criterion(**base, kind="free_text")


def compile_trial(trial: dict) -> TrialCriteria:
    el = trial["eligibility"]
    crit = [compile_text(t, "inclusion") for t in el["inclusion"]] + [compile_text(t, "exclusion") for t in el["exclusion"]]
    return TrialCriteria(nct_id=trial["nct_id"], criteria=crit)


def validate(c: Criterion) -> Criterion:
    """Reject compiler output that refers to things outside the vocabulary (used on LLM output)."""
    if c.kind == "lab" and (c.subject not in vocab.LABS or (c.unit and c.unit not in vocab.LABS[c.subject]["units"])):
        return Criterion(text=c.text, section=c.section, kind="free_text", compiled_by=c.compiled_by + "+demoted")
    if c.kind == "condition" and c.subject not in vocab.CONDITIONS:
        return Criterion(text=c.text, section=c.section, kind="free_text", compiled_by=c.compiled_by + "+demoted")
    if c.kind == "medication" and c.subject not in vocab.MEDICATIONS:
        return Criterion(text=c.text, section=c.section, kind="free_text", compiled_by=c.compiled_by + "+demoted")
    return c
