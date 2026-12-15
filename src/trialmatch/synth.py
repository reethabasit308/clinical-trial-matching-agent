"""Synthetic patients: ground-truth facts and the chart the matcher actually sees.

Each patient is generated as *facts* (diagnoses, lab values in canonical
units with dates, medication periods, things only a clinician's note would
say). The facts are then rendered into a chart the way real charts look:
ICD-10 codes, LOINC observations reported in whichever unit the lab used,
ingredient-level medication orders, and free-text notes that affirm, negate,
or never mention a fact.

Traps are deliberate: an HbA1c reported in mmol/mol, a lab outside the
criterion's window, an SGLT2 inhibitor stopped seven weeks ago, "denies
pregnancy", a family history only mentioned in a note.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import vocab

TODAY = date(2026, 12, 1)
NOTE_FACTS = {
    "pregnant": ("Patient reports she is currently pregnant, approximately 14 weeks.", "Denies pregnancy and is not breastfeeding."),
    "planned cardiac surgery": ("Scheduled for CABG with cardiothoracic surgery next month.", "No cardiac surgery planned at this time."),
    "medullary thyroid carcinoma": ("Family history notable for medullary thyroid carcinoma in her mother.",
                                    "No personal or family history of thyroid cancer."),
    "active bleeding": ("Ongoing GI bleed with melena this week; hemoglobin dropping.", "No signs of bleeding; stool guaiac negative."),
}


@dataclass
class Facts:
    patient_id: str
    birth_date: date
    sex: str
    x: float
    y: float
    conditions: set[str] = field(default_factory=set)
    labs: list[tuple[str, float, str, date]] = field(default_factory=list)  # lab, canonical value, reported unit, date
    meds: list[tuple[str, date, date | None]] = field(default_factory=list)  # class, start, end
    notes: dict[str, bool | None] = field(default_factory=dict)  # fact -> True (affirmed), False (negated); missing = not mentioned

    @property
    def age(self) -> int:
        b = self.birth_date
        return TODAY.year - b.year - ((TODAY.month, TODAY.day) < (b.month, b.day))


def _ago(days: int) -> date:
    return TODAY - timedelta(days=days)


class Gen:
    def __init__(self, seed: int):
        self.r = random.Random(seed)

    def base(self, i: int, age_lo: int, age_hi: int, sex: str | None = None) -> Facts:
        age = self.r.randint(age_lo, age_hi)
        bd = TODAY - timedelta(days=age * 365 + self.r.randint(10, 300))
        loc = self.r.choice([(28, 32), (70, 62), (88, 22), (50, 50)])
        return Facts(f"PT{i:04d}", bd, sex or self.r.choice(["female", "male"]), loc[0] + self.r.uniform(-5, 5), loc[1] + self.r.uniform(-5, 5))

    def lab(self, f: Facts, lab: str, value: float, days_ago: int, unit: str | None = None) -> None:
        f.labs.append((lab, round(value, 2), unit or vocab.LABS[lab]["unit"], _ago(days_ago)))

    def maybe_note(self, f: Facts, fact: str, p_mention: float = 0.7) -> None:
        if self.r.random() < p_mention:
            f.notes[fact] = self.r.random() < 0.3

    def diabetic(self, i: int) -> Facts:
        f = self.base(i, 30, 80)
        f.conditions.add("type 2 diabetes")
        r = self.r
        self.lab(f, "hba1c", r.uniform(6.5, 11.2), r.choice([20, 45, 80, 140]), unit=r.choice(["%", "%", "mmol/mol"]))
        self.lab(f, "egfr", r.uniform(30, 105), r.choice([30, 100, 200]))
        if r.random() < 0.85:
            f.meds.append(("metformin", _ago(r.choice([40, 200, 800])), None))
        if r.random() < 0.2:
            f.meds.append(("insulin", _ago(300), None))
        if r.random() < 0.25:
            f.meds.append(("sglt2 inhibitor", _ago(400), _ago(r.choice([50, 240]))))
        if r.random() < 0.1:
            f.conditions.add("diabetic ketoacidosis")
        if r.random() < 0.3:
            self.lab(f, "bmi", r.uniform(27, 40), 60)
        if f.sex == "female" and f.age < 50:
            self.maybe_note(f, "pregnant", 0.8)
        return f

    def ckd(self, i: int) -> Facts:
        f = self.diabetic(i)
        f.conditions.add("chronic kidney disease stage 3 or 4")
        r = self.r
        f.labs = [x for x in f.labs if x[0] != "egfr"]
        self.lab(f, "egfr", r.uniform(18, 62), r.choice([20, 60, 120]))
        if r.random() < 0.5:
            self.lab(f, "uacr", r.uniform(150, 900), r.choice([40, 200]), unit="mg/mmol")  # value canonical, reported in mg/mmol
        else:
            self.lab(f, "uacr", r.uniform(150, 900), r.choice([40, 200]))
        self.lab(f, "potassium", r.uniform(4.0, 5.6), r.choice([10, 60]))
        if r.random() < 0.08:
            f.conditions.add("kidney transplant")
        if r.random() < 0.08:
            f.conditions.add("dialysis")
        return f

    def heart_failure(self, i: int) -> Facts:
        f = self.base(i, 45, 88)
        r = self.r
        f.conditions |= {"heart failure", "hypertension"}
        self.lab(f, "lvef", r.uniform(20, 55), r.choice([100, 300, 500]))
        self.lab(f, "ntprobnp", r.uniform(250, 4000), r.choice([30, 120]), unit=r.choice(["pg/mL", "ng/L"]))
        self.lab(f, "egfr", r.uniform(15, 80), 40)
        self.maybe_note(f, "planned cardiac surgery", 0.6)
        return f

    def obesity(self, i: int) -> Facts:
        f = self.base(i, 20, 70)
        r = self.r
        self.lab(f, "bmi", r.uniform(27, 44), r.choice([20, 70, 150]))
        if r.random() < 0.15:
            f.conditions.add("pancreatitis")
        if r.random() < 0.15:
            f.conditions.add("type 2 diabetes")
        self.maybe_note(f, "medullary thyroid carcinoma", 0.6)
        if f.sex == "female" and f.age < 50:
            self.maybe_note(f, "pregnant", 0.6)
        return f

    def hypertension(self, i: int) -> Facts:
        f = self.base(i, 35, 85)
        r = self.r
        f.conditions.add("hypertension")
        self.lab(f, "sbp", r.uniform(128, 182), r.choice([7, 20, 60]))
        self.lab(f, "egfr", r.uniform(30, 100), 50)
        if r.random() < 0.7:
            f.meds.append(("thiazide diuretic", _ago(500), None if r.random() < 0.8 else _ago(30)))
        return f

    def afib(self, i: int) -> Facts:
        f = self.base(i, 66, 92)
        r = self.r
        f.conditions |= {"atrial fibrillation", "hypertension"}
        self.lab(f, "alt", r.uniform(15, 180), r.choice([30, 200]))
        self.maybe_note(f, "active bleeding", 0.7)
        return f

    def copd(self, i: int) -> Facts:
        f = self.base(i, 45, 85)
        f.conditions.add("chronic obstructive pulmonary disease")
        if self.r.random() < 0.2:
            f.conditions.add("asthma")
        return f


def patients(n: int = 64, seed: int = 21) -> list[Facts]:
    g = Gen(seed)
    kinds = [g.diabetic, g.diabetic, g.ckd, g.heart_failure, g.obesity, g.hypertension, g.afib, g.copd]
    return [kinds[i % len(kinds)](i) for i in range(n)]


def chart(f: Facts, seed: int = 0) -> dict:
    """Render facts as the chart the matcher reads."""
    r = random.Random(f"{f.patient_id}-{seed}")
    conditions = []
    for c in sorted(f.conditions):
        prefix = r.choice(vocab.CONDITIONS[c])
        conditions.append({"code": prefix if "." in prefix else prefix + ".9", "display": c})
    obs = []
    for i, (lab, value, unit, when) in enumerate(f.labs):
        scale, offset = vocab.LABS[lab]["units"][unit]
        reported = (value - offset) / scale
        obs.append({"id": f"obs-{i}", "loinc": vocab.LABS[lab]["loinc"], "value": round(reported, 2), "unit": unit, "date": when.isoformat()})
    meds = []
    for i, (cls, start, end) in enumerate(f.meds):
        meds.append({"id": f"med-{i}", "ingredient": r.choice(vocab.MEDICATIONS[cls]), "start": start.isoformat(),
                     "end": end.isoformat() if end else None})
    sentences = ["Seen in clinic for follow-up.", "Reviewed medications and recent labs."]
    for fact, affirmed in f.notes.items():
        sentences.append(NOTE_FACTS[fact][0] if affirmed else NOTE_FACTS[fact][1])
    r.shuffle(sentences)
    return {
        "patient_id": f.patient_id, "birth_date": f.birth_date.isoformat(), "sex": f.sex, "x": round(f.x, 1), "y": round(f.y, 1),
        "conditions": conditions, "observations": obs, "medications": meds,
        "notes": [{"id": "note-1", "date": _ago(5).isoformat(), "text": " ".join(sentences)}],
    }
