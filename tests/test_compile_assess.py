from datetime import date

from trialmatch import notes
from trialmatch.assess import assess, check
from trialmatch.criteria import Criterion, compile_text, validate
from trialmatch.record import Record

TODAY = date(2026, 12, 1)


def chart(**kw):
    base = {"patient_id": "X", "birth_date": "1970-06-01", "sex": "female", "x": 30, "y": 30, "conditions": [], "observations": [],
            "medications": [], "notes": []}
    return Record({**base, **kw}, TODAY)


def test_compiles_labs_with_units_and_windows():
    c = compile_text("HbA1c between 7.0% and 10.5% within the last 90 days", "inclusion")
    assert (c.kind, c.subject, c.op, c.low, c.high, c.unit, c.window_days) == ("lab", "hba1c", "between", 7.0, 10.5, "%", 90)
    c = compile_text("Stable metformin dose for at least 3 months", "inclusion")
    assert (c.kind, c.subject, c.min_duration_days) == ("medication", "metformin", 90)


def test_unfamiliar_phrasing_is_free_text_never_a_guess():
    for text in ("Patients aged 18–75", "Glycated haemoglobin 7–10.5%", "Able to swim 50 m"):
        assert compile_text(text, "inclusion").kind == "free_text"


def test_llm_output_outside_vocabulary_is_demoted():
    bad = Criterion(text="Serum troponin > 0.04", section="exclusion", kind="lab", subject="troponin", op=">", low=0.04, compiled_by="llm")
    assert validate(bad).kind == "free_text"


def test_hba1c_in_mmol_per_mol_is_converted():
    rec = chart(observations=[{"id": "o1", "loinc": "4548-4", "value": 64, "unit": "mmol/mol", "date": "2026-11-20"}])
    ch = check(compile_text("HbA1c between 7.0% and 10.5% within the last 90 days", "inclusion"), rec)
    assert ch.value is True and "= 8.007 %" in ch.evidence[0].detail


def test_stale_lab_is_unknown_not_false():
    rec = chart(observations=[{"id": "o1", "loinc": "62238-1", "value": 70, "unit": "mL/min/1.73m2", "date": "2026-01-10"}])
    ch = check(compile_text("eGFR ≥ 45 mL/min/1.73m2 within the last 180 days", "inclusion"), rec)
    assert ch.value is None and "latest is 2026-01-10" in ch.note


def test_medication_windows():
    rec = chart(medications=[{"id": "m1", "ingredient": "dapagliflozin", "start": "2025-01-01", "end": "2026-10-10"},
                             {"id": "m2", "ingredient": "metformin", "start": "2026-10-20", "end": None}])
    assert check(compile_text("Treatment with an SGLT2 inhibitor in the past 6 months", "exclusion"), rec).value is True
    stable = check(compile_text("Stable metformin dose for at least 3 months", "inclusion"), rec)
    assert stable.value is False and "less than 90 days" in stable.note


def test_notes_need_a_real_quote_and_respect_negation():
    n = [{"id": "n1", "text": "Seen today. Denies pregnancy and is not breastfeeding."}]
    f = notes.CueReviewer().review("Pregnant or breastfeeding", n)
    assert f.answer is False and f.quote == "Denies pregnancy and is not breastfeeding."
    fake = notes.Finding(True, "Patient is pregnant.", "n1", "llm")
    assert notes.verify_quote(fake, n).answer is None
    assert notes.CueReviewer().review("Pregnant or breastfeeding", [{"id": "n2", "text": "Routine visit."}]).answer is None


def test_decisions():
    t = {"nct_id": "T", "eligibility": {"inclusion": ["Age ≥ 18 years", "Diagnosis of type 2 diabetes"], "exclusion": ["Pregnant or breastfeeding"]}}
    crit = [compile_text(x, "inclusion") for x in t["eligibility"]["inclusion"]] + [compile_text("Pregnant or breastfeeding", "exclusion")]
    diabetic = [{"code": "E11.9", "display": "type 2 diabetes"}]
    assert assess("T", crit, chart(conditions=diabetic)).decision == "needs_review"  # pregnancy not documented
    assert assess("T", crit, chart(conditions=diabetic, notes=[{"id": "n", "text": "Denies pregnancy."}])).decision == "eligible"
    assert assess("T", crit, chart(conditions=diabetic, notes=[{"id": "n", "text": "She is pregnant."}])).decision == "ineligible"
    assert assess("T", crit, chart()).decision == "ineligible"
