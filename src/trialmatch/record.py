"""Read access to a patient chart (FHIR-lite JSON) for criterion checks."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from . import vocab

LOINC_TO_LAB = {spec["loinc"]: lab for lab, spec in vocab.LABS.items()}


@dataclass
class Evidence:
    source: str          # resource id or note id
    detail: str

    def as_dict(self) -> dict:
        return {"source": self.source, "detail": self.detail}


class Record:
    def __init__(self, chart: dict, today: date):
        self.chart = chart
        self.today = today

    @property
    def patient_id(self) -> str:
        return self.chart["patient_id"]

    @property
    def age(self) -> int:
        b = date.fromisoformat(self.chart["birth_date"])
        return self.today.year - b.year - ((self.today.month, self.today.day) < (b.month, b.day))

    def conditions(self, name: str) -> list[dict]:
        prefixes = vocab.CONDITIONS[name]
        return [c for c in self.chart["conditions"] if any(c["code"].startswith(p) for p in prefixes)]

    def condition_names(self) -> list[str]:
        return sorted({n for n in vocab.CONDITIONS if self.conditions(n)})

    def labs(self, lab: str) -> list[dict]:
        """Observations for a lab, newest first, each with a canonical value (None if the unit is unknown)."""
        out = []
        for o in self.chart["observations"]:
            if LOINC_TO_LAB.get(o["loinc"]) == lab:
                out.append({**o, "canonical": vocab.to_canonical(lab, o["value"], o["unit"])})
        return sorted(out, key=lambda o: o["date"], reverse=True)

    def medications(self, cls: str) -> list[dict]:
        names = vocab.MEDICATIONS[cls]
        return [m for m in self.chart["medications"] if m["ingredient"].lower() in names]

    def notes(self) -> list[dict]:
        return self.chart.get("notes", [])
