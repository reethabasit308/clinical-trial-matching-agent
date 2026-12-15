"""The matching agent as a LangGraph workflow.

    retrieve ─► assess (one branch per candidate trial, in parallel) ─► rank ─► coordinator ─► record
                                                                                 (interrupt)

The coordinator sees every assessed trial with its blocking criteria and what
still needs verifying, and decides per trial: contact the patient, verify
first, or not suitable (with a reason). The agent never contacts anyone or
enrolls anyone; it prepares the decision.
"""
from __future__ import annotations

import operator
from datetime import date
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt

from .assess import assess
from .criteria import compile_trial
from .record import Record
from .retrieve import Index, query_for

DECISIONS = ("contact", "verify_first", "not_suitable")


class State(TypedDict, total=False):
    chart: dict
    today: str
    candidates: list[dict]
    assessments: Annotated[list[dict], operator.add]
    shortlist: list[dict]
    decisions: dict


class Branch(TypedDict):
    chart: dict
    today: str
    nct_id: str
    retrieval: dict


def build(index: Index, compiled: dict | None = None, reviewer=None, checkpointer=None):
    compiled = compiled or {nct: compile_trial(t) for nct, t in index.trials.items()}

    def retrieve(state: State) -> dict:
        rec = Record(state["chart"], date.fromisoformat(state["today"]))
        return {"candidates": index.search(query_for(rec), state["chart"])}

    def fan_out(state: State):
        if not state["candidates"]:
            return "rank"
        return [Send("assess_trial", {"chart": state["chart"], "today": state["today"], "nct_id": c["nct_id"], "retrieval": c})
                for c in state["candidates"]]

    def assess_trial(b: Branch) -> dict:
        rec = Record(b["chart"], date.fromisoformat(b["today"]))
        a = assess(b["nct_id"], compiled[b["nct_id"]].criteria, rec, reviewer)
        return {"assessments": [{**a.as_dict(), "score": list(a.score()), "retrieval": b["retrieval"],
                                 "title": index.trials[b["nct_id"]]["title"]}]}

    def rank(state: State) -> dict:
        ranked = sorted(state.get("assessments", []), key=lambda a: tuple(a["score"]), reverse=True)
        return {"shortlist": [a for a in ranked if a["decision"] in ("eligible", "needs_review")]}

    def coordinator(state: State) -> dict:
        if not state["shortlist"]:
            return {"decisions": {}}
        answer = interrupt({
            "patient_id": state["chart"]["patient_id"],
            "shortlist": [{k: a[k] for k in ("nct_id", "title", "decision", "to_verify")} for a in state["shortlist"]],
            "allowed": DECISIONS,
        })
        return {"decisions": answer}  # already validated by resume(); see validate()

    g = StateGraph(State)
    g.add_node("retrieve", retrieve)
    g.add_node("assess_trial", assess_trial)
    g.add_node("rank", rank)
    g.add_node("coordinator", coordinator)
    g.add_edge(START, "retrieve")
    g.add_conditional_edges("retrieve", fan_out, ["assess_trial", "rank"])
    g.add_edge("assess_trial", "rank")
    g.add_edge("rank", "coordinator")
    g.add_edge("coordinator", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


def validate(shortlist: list[dict], decisions: dict) -> None:
    """Check a coordinator's answer before it reaches the graph.

    Validation happens outside the paused node: a node that raised would keep
    the rejected answer as its resume value, and the corrected answer would
    never be seen.
    """
    known = {a["nct_id"]: a["decision"] for a in shortlist}
    for nct, d in decisions.items():
        if nct not in known:
            raise ValueError(f"{nct} is not on the shortlist")
        if d.get("decision") not in DECISIONS:
            raise ValueError(f"{nct}: decision must be one of {DECISIONS}")
        if d["decision"] == "not_suitable" and not d.get("reason"):
            raise ValueError(f"{nct}: not_suitable needs a reason")
        if d["decision"] == "contact" and known[nct] != "eligible":
            raise ValueError(f"{nct}: only trials assessed as eligible can go straight to contact; use verify_first")


def resume(app, thread: str, decisions: dict) -> dict:
    cfg = {"configurable": {"thread_id": thread}}
    validate(app.get_state(cfg).values.get("shortlist", []), decisions)
    return app.invoke(Command(resume=decisions), cfg)
