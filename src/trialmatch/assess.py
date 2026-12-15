"""Check compiled criteria against a chart and decide trial eligibility.

Each criterion gets True (the statement holds), False, or None (cannot be
determined from the chart), with the evidence used. Unknown is a first-class
answer: a lab outside the window or a fact the notes never mention is not
treated as "absent". The trial decision follows from the criteria:

* any exclusion True or inclusion False      -> ineligible
* no inclusion other than age positively met -> no_evidence (nothing ties the patient to the trial yet)
* otherwise any unknown                     -> needs_review, with what to check
* otherwise                                 -> eligible
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from . import notes as notes_mod
from . import vocab
from .criteria import Criterion
from .record import Evidence, Record


@dataclass
class Check:
    criterion: Criterion
    value: bool | None
    evidence: list[Evidence] = field(default_factory=list)
    note: str | None = None

    def as_dict(self) -> dict:
        return {"text": self.criterion.text, "section": self.criterion.section, "kind": self.criterion.kind, "value": self.value,
                "evidence": [e.as_dict() for e in self.evidence], "note": self.note}


def _cmp(v: float, c: Criterion) -> bool:
    return {"between": lambda: c.low <= v <= c.high, ">=": lambda: v >= c.low, ">": lambda: v > c.low,
            "<=": lambda: v <= c.low, "<": lambda: v < c.low}[c.op]()


def check(c: Criterion, rec: Record, reviewer=None) -> Check:
    if c.kind == "age":
        return Check(c, _cmp(rec.age, c), [Evidence("Patient.birthDate", f"age {rec.age}")])
    if c.kind == "condition":
        hits = rec.conditions(c.subject)
        return Check(c, bool(hits), [Evidence(h["code"], h["display"]) for h in hits],
                     None if hits else f"no {c.subject} code ({', '.join(vocab.CONDITIONS[c.subject])}) on the problem list")
    if c.kind == "lab":
        obs = rec.labs(c.subject)
        since = rec.today - timedelta(days=c.window_days) if c.window_days else None
        recent = [o for o in obs if since is None or date.fromisoformat(o["date"]) >= since]
        if not recent:
            stale = f"; latest is {obs[0]['date']}" if obs else ""
            return Check(c, None, note=f"no {c.subject} within {c.window_days} days{stale}: order or obtain a current result")
        o = recent[0]
        if o["canonical"] is None:
            return Check(c, None, [Evidence(o["id"], f"{o['value']} {o['unit']}")], note=f"unit {o['unit']} cannot be converted")
        detail = f"{o['value']} {o['unit']} on {o['date']}" + (f" (= {o['canonical']} {vocab.LABS[c.subject]['unit']})"
                                                               if o["unit"] != vocab.LABS[c.subject]["unit"] else "")
        return Check(c, _cmp(o["canonical"], c), [Evidence(o["id"], detail)])
    if c.kind == "medication":
        meds = rec.medications(c.subject)
        if c.op == "current":
            need = c.min_duration_days or 0
            ok = [m for m in meds if m["end"] is None and (rec.today - date.fromisoformat(m["start"])).days >= need]
            note = None
            if not ok and any(m["end"] is None for m in meds):
                note = f"on {c.subject} for less than {need} days"
            return Check(c, bool(ok), [Evidence(m["id"], f"{m['ingredient']} since {m['start']}") for m in ok or meds], note)
        since = rec.today - timedelta(days=c.window_days)
        hits = [m for m in meds if m["end"] is None or date.fromisoformat(m["end"]) >= since]
        return Check(c, bool(hits), [Evidence(m["id"], f"{m['ingredient']} {m['start']} to {m['end'] or 'now'}") for m in hits or meds])
    # free text: notes, quote required
    reviewer = reviewer or notes_mod.CueReviewer()
    f = notes_mod.verify_quote(reviewer.review(c.text, rec.notes()), rec.notes())
    if f.answer is None:
        return Check(c, None, note="not documented in the notes: ask the patient or care team")
    return Check(c, f.answer, [Evidence(f.note_id, f'"{f.quote}"')])


@dataclass
class Assessment:
    nct_id: str
    decision: str
    checks: list[Check]

    @property
    def to_verify(self) -> list[str]:
        return [ch.note or ch.criterion.text for ch in self.checks if ch.value is None]

    @property
    def blocking(self) -> list[str]:
        return [ch.criterion.text for ch in self.checks
                if (ch.criterion.section == "exclusion" and ch.value is True) or (ch.criterion.section == "inclusion" and ch.value is False)]

    def score(self) -> tuple:
        rank = {"eligible": 3, "needs_review": 2, "no_evidence": 1, "ineligible": 0}[self.decision]
        return (rank, -len(self.to_verify))

    def as_dict(self) -> dict:
        return {"nct_id": self.nct_id, "decision": self.decision, "blocking": self.blocking, "to_verify": self.to_verify,
                "checks": [c.as_dict() for c in self.checks]}


def decide(checks: list[Check]) -> str:
    inc = [c.value for c in checks if c.criterion.section == "inclusion"]
    exc = [c.value for c in checks if c.criterion.section == "exclusion"]
    if any(v is True for v in exc) or any(v is False for v in inc):
        return "ineligible"
    if not any(c.value is True for c in checks if c.criterion.section == "inclusion" and c.criterion.kind != "age"):
        return "no_evidence"
    if any(v is None for v in inc + exc):
        return "needs_review"
    return "eligible"


def assess(nct_id: str, criteria: list[Criterion], rec: Record, reviewer=None) -> Assessment:
    checks = [check(c, rec, reviewer) for c in criteria]
    return Assessment(nct_id, decide(checks), checks)
