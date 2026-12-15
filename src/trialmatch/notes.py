"""Free-text criteria checked against clinical notes.

A finding only counts with a verbatim quote from the note. The offline
reviewer uses cue phrases with sentence-level negation; the LLM reviewer
(``llm.LLMNoteReviewer``) must return a quote too, and a quote that is not
in the note is discarded. No quote means "unknown", which sends the trial to
a coordinator rather than guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CUES = {
    "pregnant": ["pregnant", "pregnancy", "breastfeeding", "lactating"],
    "planned cardiac surgery": ["cabg", "cardiac surgery", "valve replacement", "cardiothoracic surgery"],
    "medullary thyroid carcinoma": ["medullary thyroid", "thyroid cancer", "men2", "mtc"],
    "active bleeding": ["bleed", "bleeding", "melena", "hematochezia", "hemorrhage"],
}
TRIGGERS = {  # criterion text -> cue set
    "pregnant or breastfeeding": "pregnant",
    "planned cardiac surgery within 6 months": "planned cardiac surgery",
    "personal or family history of medullary thyroid carcinoma": "medullary thyroid carcinoma",
    "active bleeding": "active bleeding",
}
NEGATION = re.compile(r"\b(denies|no|not|negative|without|ruled out|none)\b", re.IGNORECASE)


@dataclass
class Finding:
    answer: bool | None
    quote: str | None
    note_id: str | None
    method: str


def topic(criterion_text: str) -> str | None:
    return TRIGGERS.get(criterion_text.strip().lower().rstrip("."))


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.;!?])\s+", text) if s.strip()]


class CueReviewer:
    def review(self, criterion_text: str, notes: list[dict]) -> Finding:
        t = topic(criterion_text)
        if t is None:
            return Finding(None, None, None, "cue:no-cues")
        negated = None
        for note in notes:
            for s in sentences(note["text"]):
                low = s.lower()
                hit = next((c for c in CUES[t] if re.search(rf"\b{re.escape(c)}", low)), None)
                if not hit:
                    continue
                neg = NEGATION.search(low)
                if neg and neg.start() < low.index(hit):
                    negated = negated or Finding(False, s, note["id"], "cue")
                else:
                    return Finding(True, s, note["id"], "cue")
        return negated or Finding(None, None, None, "cue:not-mentioned")


def verify_quote(f: Finding, notes: list[dict]) -> Finding:
    """Drop any finding whose quote is not literally in the cited note."""
    if f.answer is None:
        return f
    note = next((n for n in notes if n["id"] == f.note_id), None)
    if not f.quote or note is None or f.quote.strip() not in note["text"]:
        return Finding(None, None, None, f.method + ":unverified-quote")
    return f
