import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from trialmatch import api, synth  # noqa: E402


def test_match_review_decide(cohort):
    client = TestClient(api.app)
    chart = next(synth.chart(p) for p in cohort if "chronic obstructive pulmonary disease" in p.conditions and "asthma" not in p.conditions)
    m = client.post("/matches", json=chart).json()
    assert m["awaiting_coordinator"]
    nct = next(a["nct_id"] for a in m["assessments"] if a["decision"] == "eligible")
    bad = client.post(f"/matches/{m['match_id']}/decisions", json={nct: {"decision": "enroll"}})
    assert bad.status_code == 422
    ok = client.post(f"/matches/{m['match_id']}/decisions", json={nct: {"decision": "contact"}}).json()
    assert ok["decisions"][nct]["decision"] == "contact" and not ok["awaiting_coordinator"]
    assert client.post(f"/matches/{m['match_id']}/decisions", json={}).status_code == 409
    assert client.get("/trials/NCT90000001/criteria").json()["criteria"][2]["subject"] == "hba1c"
    assert client.post("/matches", json={"patient_id": "x"}).status_code == 422
