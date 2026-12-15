import pytest

from trialmatch import evaluate, graph, synth


def test_matches_independent_reference_on_the_synthetic_cohort():
    r = evaluate.run()
    assert r["criterion_accuracy"] == 1.0, r["errors"][:5]
    assert r["decision_accuracy"] == 1.0
    assert r["screening_recall"] == 1.0 and r["screening_precision"] == 1.0
    assert r["retrieval_recall_at_k"] >= 0.95
    assert r["worth_screening"] > 10


def test_closed_and_distant_trials_are_never_retrieved(index, cohort):
    for p in cohort[:20]:
        found = index.search("type 2 diabetes", synth.chart(p))
        assert "NCT90000006" not in {f["nct_id"] for f in found}  # enrolment complete
        assert all(f["nearest_site_miles"] <= 120 for f in found)


def _first_with_shortlist(app, cohort, want="eligible"):
    for p in cohort:
        cfg = {"configurable": {"thread_id": p.patient_id + want}}
        out = app.invoke({"chart": synth.chart(p), "today": synth.TODAY.isoformat()}, cfg)
        if any(a["decision"] == want for a in out.get("shortlist", [])):
            return cfg, out
    raise AssertionError("no patient with that kind of shortlist")


def test_graph_waits_for_the_coordinator_and_enforces_rules(index, cohort):
    app = graph.build(index)
    cfg, out = _first_with_shortlist(app, cohort, "needs_review")
    pending = app.get_state(cfg).tasks[0].interrupts[0].value
    nct = next(a["nct_id"] for a in out["shortlist"] if a["decision"] == "needs_review")
    assert nct in {s["nct_id"] for s in pending["shortlist"]}
    with pytest.raises(ValueError, match="verify_first"):
        graph.resume(app, cfg["configurable"]["thread_id"], {nct: {"decision": "contact"}})
    done = graph.resume(app, cfg["configurable"]["thread_id"], {nct: {"decision": "verify_first"}})
    assert done["decisions"][nct]["decision"] == "verify_first"


def test_not_suitable_needs_a_reason(index, cohort):
    app = graph.build(index)
    cfg, out = _first_with_shortlist(app, cohort, "eligible")
    nct = next(a["nct_id"] for a in out["shortlist"] if a["decision"] == "eligible")
    with pytest.raises(ValueError, match="reason"):
        graph.resume(app, cfg["configurable"]["thread_id"], {nct: {"decision": "not_suitable"}})
    done = graph.resume(app, cfg["configurable"]["thread_id"], {nct: {"decision": "contact"}})
    assert done["decisions"][nct]["decision"] == "contact"
