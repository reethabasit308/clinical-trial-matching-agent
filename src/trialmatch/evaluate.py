"""Evaluation against labels from the independent reference implementation.

Four measurements:

* compiler accuracy: compiled criteria vs hand annotations, field by field;
* criterion accuracy: every criterion of every recruiting trial, for every
  patient, the checked value vs the reference label (True/False/unknown);
* screening precision/recall: trials the matcher shortlists (eligible or
  needs review) vs trials the reference says are worth screening;
* retrieval recall@k: of the trials worth screening that are recruiting and
  within reach, how many retrieval returned.

``regression`` compares a run with a saved baseline so CI fails on a drop.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import reference, synth
from .assess import assess
from .criteria import compile_trial
from .record import Record
from .retrieve import Index, load_trials, query_for

FIELDS = ("kind", "subject", "op", "low", "high", "window_days", "min_duration_days")


def _norm(x):
    return float(x) if isinstance(x, int) and not isinstance(x, bool) else x


def run(n_patients: int = 64, seed: int = 21, reviewer=None, k: int = 4) -> dict:
    trials = load_trials()
    index = Index(trials)
    ann = reference.annotations()
    compiled = {n: compile_trial(t) for n, t in trials.items()}

    fields_ok = fields_total = crit_exact = crit_total = 0
    for nct, tc in compiled.items():
        for c, a in zip(tc.criteria, ann[nct], strict=True):
            crit_total += 1
            ok = True
            for f in FIELDS:
                if f == "subject" and c.kind == "free_text":
                    continue
                fields_total += 1
                same = _norm(getattr(c, f)) == _norm(a.get(f))
                fields_ok += same
                ok &= same
            crit_exact += ok

    agree = total = unknown_agree = unknown_total = 0
    tp = fp = fn = 0
    retrieved_hits = retrieval_total = 0
    decisions_agree = decisions_total = 0
    errors = []
    for p in synth.patients(n_patients, seed):
        chart = synth.chart(p)
        rec = Record(chart, synth.TODAY)
        found = {c["nct_id"] for c in index.search(query_for(rec), chart, k=k)}
        for nct, tc in compiled.items():
            if trials[nct]["status"] != "recruiting":
                continue
            secs = [c.section for c in tc.criteria]
            gold = [reference.label(a, p) for a in ann[nct]]
            a = assess(nct, tc.criteria, rec, reviewer)
            for ch, g in zip(a.checks, gold, strict=True):
                total += 1
                agree += ch.value == g
                if g is None:
                    unknown_total += 1
                    unknown_agree += ch.value is None
                if ch.value != g and len(errors) < 20:
                    errors.append({"patient": p.patient_id, "trial": nct, "criterion": ch.criterion.text, "got": ch.value, "gold": g})
            gold_decision = reference.decide(gold, secs, [x["kind"] for x in ann[nct]])
            decisions_agree += gold_decision == a.decision
            decisions_total += 1
            worth, shortlisted = gold_decision in ("eligible", "needs_review"), a.decision in ("eligible", "needs_review")
            tp += worth and shortlisted
            fp += shortlisted and not worth
            fn += worth and not shortlisted
            within = min(((s["x"] - chart["x"]) ** 2 + (s["y"] - chart["y"]) ** 2) ** 0.5 for s in trials[nct]["sites"]) <= 120
            if worth and within:
                retrieval_total += 1
                retrieved_hits += nct in found
    return {
        "compiler_field_accuracy": round(fields_ok / fields_total, 4),
        "compiler_criterion_exact": round(crit_exact / crit_total, 4),
        "criterion_accuracy": round(agree / total, 4),
        "unknown_recall": round(unknown_agree / max(unknown_total, 1), 4),
        "decision_accuracy": round(decisions_agree / max(decisions_total, 1), 4),
        "screening_precision": round(tp / max(tp + fp, 1), 4),
        "screening_recall": round(tp / max(tp + fn, 1), 4),
        "retrieval_recall_at_k": round(retrieved_hits / max(retrieval_total, 1), 4),
        "k": k,
        "criteria_checked": total,
        "worth_screening": tp + fn,
        "errors": errors,
    }


def regression(current: dict, baseline_path: Path, tolerance: float = 0.01) -> list[str]:
    base = json.loads(baseline_path.read_text())
    return [f"{m}: {current[m]} < baseline {base[m]}" for m in base if isinstance(base[m], float) and current.get(m, 0) < base[m] - tolerance]


def today() -> date:
    return synth.TODAY
