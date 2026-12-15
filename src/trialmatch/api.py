"""HTTP API: run a match for a chart, review the shortlist, record coordinator decisions."""
from __future__ import annotations

import uuid
from functools import cache

from fastapi import Body, FastAPI, HTTPException

from . import graph, llm
from .criteria import compile_trial
from .retrieve import Index, load_trials
from .synth import TODAY

app = FastAPI(title="clinical-trial-matching-agent", version="0.1.0")


@cache
def index() -> Index:
    return Index(load_trials())


@cache
def agent():
    p = llm.provider()
    return graph.build(index(), reviewer=llm.LLMNoteReviewer(p) if p else None)


def _view(thread: str) -> dict:
    cfg = {"configurable": {"thread_id": thread}}
    st = agent().get_state(cfg)
    if not st.values:
        raise HTTPException(404, "unknown match")
    pending = [i.value for t in st.tasks for i in t.interrupts]
    return {"match_id": thread, "candidates": st.values.get("candidates", []), "assessments": st.values.get("assessments", []),
            "awaiting_coordinator": bool(pending), "decisions": st.values.get("decisions")}


@app.post("/matches")
def start(chart: dict = Body(...), today: str = TODAY.isoformat()) -> dict:
    for key in ("patient_id", "birth_date", "sex", "x", "y", "conditions", "observations", "medications"):
        if key not in chart:
            raise HTTPException(422, f"chart is missing {key}")
    thread = str(uuid.uuid4())
    agent().invoke({"chart": chart, "today": today}, {"configurable": {"thread_id": thread}})
    return _view(thread)


@app.get("/matches/{match_id}")
def get(match_id: str) -> dict:
    return _view(match_id)


@app.post("/matches/{match_id}/decisions")
def decide(match_id: str, decisions: dict = Body(...)) -> dict:
    if not _view(match_id)["awaiting_coordinator"]:
        raise HTTPException(409, "this match is not waiting for a decision")
    try:
        graph.resume(agent(), match_id, decisions)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _view(match_id)


@app.get("/trials/{nct_id}/criteria")
def criteria(nct_id: str) -> dict:
    t = index().trials.get(nct_id)
    if not t:
        raise HTTPException(404, "unknown trial")
    return compile_trial(t).model_dump()
