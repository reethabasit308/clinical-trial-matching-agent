"""Find candidate trials for a patient: hard filters, then hybrid lexical and vector ranking.

Filters remove what can never match (not recruiting, no site within reach,
sex). The remaining trials are ranked by reciprocal-rank fusion of BM25 and
a hashing-trick embedding over title, conditions and summary, with the query
built from the patient's coded problems.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

CORPUS = Path(__file__).resolve().parents[2] / "corpus" / "trials"
TOKEN = re.compile(r"[a-z0-9]+")
STOP = {"a", "an", "and", "the", "of", "in", "with", "for", "to", "on", "or", "by", "at", "as", "is", "are", "be", "without", "who", "do",
        "not"}


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


def load_trials(path: Path = CORPUS) -> dict[str, dict]:
    return {t["nct_id"]: t for t in (json.loads(p.read_text()) for p in sorted(path.glob("*.json")))}


def doc_text(t: dict) -> str:
    return " ".join([t["title"], " ".join(t["conditions"]) * 2, t["summary"]])


def embed(text: str, dim: int = 256) -> np.ndarray:
    v = np.zeros(dim)
    toks = tokens(text)
    for gram in toks + [a + "_" + b for a, b in zip(toks, toks[1:], strict=False)]:
        h = hash_(gram)
        v[h % dim] += 1 if (h >> 8) & 1 else -1
    n = np.linalg.norm(v)
    return v / n if n else v


def hash_(s: str) -> int:
    h = 2166136261
    for ch in s.encode():
        h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    return h


@dataclass
class Index:
    trials: dict[str, dict]

    def __post_init__(self) -> None:
        self.ids = list(self.trials)
        self.docs = [tokens(doc_text(self.trials[i])) for i in self.ids]
        self.df = Counter(t for d in self.docs for t in set(d))
        self.avgdl = sum(map(len, self.docs)) / len(self.docs)
        self.vecs = np.array([embed(doc_text(self.trials[i])) for i in self.ids])

    def bm25(self, query: list[str], k1: float = 1.2, b: float = 0.75) -> np.ndarray:
        n = len(self.docs)
        out = np.zeros(n)
        for j, d in enumerate(self.docs):
            tf = Counter(d)
            for q in query:
                if q in tf:
                    idf = math.log(1 + (n - self.df[q] + 0.5) / (self.df[q] + 0.5))
                    out[j] += idf * tf[q] * (k1 + 1) / (tf[q] + k1 * (1 - b + b * len(d) / self.avgdl))
        return out

    def search(self, query: str, patient: dict, k: int = 4, max_miles: float = 120.0) -> list[dict]:
        keep = []
        for j, i in enumerate(self.ids):
            t = self.trials[i]
            if t["status"] != "recruiting":
                continue
            if t["sex"] != "all" and t["sex"] != patient["sex"]:
                continue
            dist = min(math.hypot(s["x"] - patient["x"], s["y"] - patient["y"]) for s in t["sites"])
            if dist > max_miles:
                continue
            keep.append((j, dist))
        if not keep:
            return []
        q = tokens(query)
        lex = self.bm25(q)
        vec = self.vecs @ embed(query)
        idx = [j for j, _ in keep]
        rank_l = {j: r for r, j in enumerate(sorted(idx, key=lambda j: -lex[j]))}
        rank_v = {j: r for r, j in enumerate(sorted(idx, key=lambda j: -vec[j]))}
        fused = sorted(keep, key=lambda jd: -(1 / (60 + rank_l[jd[0]]) + 1 / (60 + rank_v[jd[0]])))
        return [{"nct_id": self.ids[j], "nearest_site_miles": round(d, 1), "bm25": round(float(lex[j]), 3), "cosine": round(float(vec[j]), 3)}
                for j, d in fused[:k] if lex[j] > 0]  # some term overlap required: hashed vectors alone are too noisy


def query_for(record) -> str:
    """Query terms from the coded problem list, plus problems implied by recent results (obesity is rarely coded)."""
    terms = record.condition_names()
    bmi = record.labs("bmi")
    if bmi and (bmi[0]["canonical"] or 0) >= 30:
        terms.append("obesity weight management")
    return " ".join(terms) or "adult"
