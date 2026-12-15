"""Independent labeller for synthetic patients.

Works on ground-truth facts (canonical units, true note facts) and the
hand-written annotations, never on the chart or the compiler's output. It
shares no code with ``assess``, so agreement between the two is evidence
rather than tautology.

Labels: True (the criterion statement holds), False, None (cannot be known
from the record: no value in the window, or a fact the notes never mention).
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import yaml

from .synth import TODAY, Facts

ANNOTATIONS = Path(__file__).resolve().parents[2] / "evals" / "annotations.yaml"


def annotations(path: Path = ANNOTATIONS) -> dict[str, list[dict]]:
    return yaml.safe_load(path.read_text())


def _cmp(v: float, a: dict) -> bool:
    op, lo, hi = a["op"], a.get("low"), a.get("high")
    return {"between": lambda: lo <= v <= hi, ">=": lambda: v >= lo, ">": lambda: v > lo, "<=": lambda: v <= lo, "<": lambda: v < lo}[op]()


def label(a: dict, f: Facts) -> bool | None:
    kind = a["kind"]
    if kind == "age":
        return _cmp(f.age, a)
    if kind == "condition":
        return a["subject"] in f.conditions
    if kind == "lab":
        since = TODAY - timedelta(days=a["window_days"]) if a.get("window_days") else None
        values = sorted((d, v) for lab, v, _, d in f.labs if lab == a["subject"] and (since is None or d >= since))
        return _cmp(values[-1][1], a) if values else None
    if kind == "medication":
        cls = [(s, e) for c, s, e in f.meds if c == a["subject"]]
        if a["op"] == "current":
            need = a.get("min_duration_days") or 0
            return any(e is None and (TODAY - s).days >= need for s, e in cls)
        since = TODAY - timedelta(days=a["window_days"])
        return any(e is None or e >= since for s, e in cls)
    if kind == "free_text":
        return f.notes.get(a["subject"])
    raise ValueError(kind)


def decide(labels: list[bool | None], sections: list[str], kinds: list[str]) -> str:
    inc = [v for v, s in zip(labels, sections, strict=True) if s == "inclusion"]
    exc = [v for v, s in zip(labels, sections, strict=True) if s == "exclusion"]
    if any(v is True for v in exc) or any(v is False for v in inc):
        return "ineligible"
    if not any(v is True for v, s, k in zip(labels, sections, kinds, strict=True) if s == "inclusion" and k != "age"):
        return "no_evidence"
    if any(v is None for v in inc + exc):
        return "needs_review"
    return "eligible"
