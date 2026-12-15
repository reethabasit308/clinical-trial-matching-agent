"""Clinical vocabulary the matcher understands: labs and units, condition and medication value sets.

Anything outside this vocabulary is not guessed at. A criterion that mentions
it is compiled as free text and checked against the notes, or left unknown.
"""
from __future__ import annotations

# lab -> (LOINC, canonical unit, {unit: (scale, offset)} so canonical = value*scale + offset, aliases)
LABS: dict[str, dict] = {
    "hba1c": {"loinc": "4548-4", "unit": "%", "units": {"%": (1, 0), "mmol/mol": (0.09148, 2.152)}, "aliases": ["hba1c", "hemoglobin a1c", "a1c"]},
    "egfr": {"loinc": "62238-1", "unit": "mL/min/1.73m2", "units": {"mL/min/1.73m2": (1, 0)}, "aliases": ["egfr"]},
    "uacr": {"loinc": "9318-7", "unit": "mg/g", "units": {"mg/g": (1, 0), "mg/mmol": (8.84, 0)},
             "aliases": ["uacr", "urine albumin-to-creatinine ratio"]},
    "potassium": {"loinc": "2823-3", "unit": "mmol/L", "units": {"mmol/L": (1, 0), "mEq/L": (1, 0)}, "aliases": ["potassium", "serum potassium"]},
    "lvef": {"loinc": "10230-1", "unit": "%", "units": {"%": (1, 0)}, "aliases": ["lvef", "ejection fraction"]},
    "ntprobnp": {"loinc": "33762-6", "unit": "pg/mL", "units": {"pg/mL": (1, 0), "ng/L": (1, 0)}, "aliases": ["nt-probnp"]},
    "bmi": {"loinc": "39156-5", "unit": "kg/m2", "units": {"kg/m2": (1, 0)}, "aliases": ["bmi", "body mass index"]},
    "sbp": {"loinc": "8480-6", "unit": "mmHg", "units": {"mmHg": (1, 0), "mm[Hg]": (1, 0)}, "aliases": ["systolic blood pressure", "sbp"]},
    "alt": {"loinc": "1742-6", "unit": "U/L", "units": {"U/L": (1, 0), "IU/L": (1, 0)}, "aliases": ["alt", "alanine aminotransferase"]},
}

# condition -> ICD-10-CM prefixes (a code matches if it starts with any prefix)
CONDITIONS: dict[str, list[str]] = {
    "type 2 diabetes": ["E11"],
    "type 1 diabetes": ["E10"],
    "chronic kidney disease stage 3 or 4": ["N18.3", "N18.4"],
    "heart failure": ["I50"],
    "hypertension": ["I10", "I11", "I12", "I13"],
    "atrial fibrillation": ["I48"],
    "diabetic ketoacidosis": ["E10.10", "E10.11", "E11.10", "E11.11", "E13.10"],
    "kidney transplant": ["Z94.0"],
    "pancreatitis": ["K85", "K86.0", "K86.1"],
    "chronic obstructive pulmonary disease": ["J44"],
    "asthma": ["J45"],
    "dialysis": ["Z99.2"],
}

# medication class -> ingredient names
MEDICATIONS: dict[str, list[str]] = {
    "metformin": ["metformin"],
    "insulin": ["insulin glargine", "insulin lispro", "insulin aspart", "insulin degludec", "nph insulin"],
    "sglt2 inhibitor": ["empagliflozin", "dapagliflozin", "canagliflozin", "ertugliflozin"],
    "thiazide diuretic": ["hydrochlorothiazide", "chlorthalidone", "indapamide"],
}


def lab_for(text: str) -> str | None:
    t = text.lower().strip()
    for key, spec in LABS.items():
        if t in spec["aliases"]:
            return key
    return None


def to_canonical(lab: str, value: float, unit: str) -> float | None:
    conv = LABS[lab]["units"].get(unit)
    if conv is None:
        return None
    return round(value * conv[0] + conv[1], 3)
