"""Demo seeding endpoint and the end-to-end demo flow (seed -> baseline -> degraded -> regression -> trace)."""
from __future__ import annotations

from agentlens.demo import run_demo


def test_seed_endpoint_creates_labeled_datasets_idempotently(client, hdr):
    r = client.post("/api/demo/seed", headers=hdr)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "seeded_demo" and body["total_cases"] == 120
    assert {d["application_type"]: d["case_count"] for d in body["datasets"]} == {"llm": 40, "rag": 40, "agent": 40}
    assert all(d["source"] == "seeded_demo" for d in body["datasets"])
    again = client.post("/api/demo/seed", headers=hdr).json()
    assert [d["id"] for d in again["datasets"]] == [d["id"] for d in body["datasets"]]
    assert client.get("/api/datasets", headers=hdr).json()["total"] == 3


def test_demo_status_reports_source(client, hdr):
    s = client.get("/api/demo/status", headers=hdr).json()
    assert s == {"seeded": False, "datasets": 0, "source": "empty"}
    client.post("/api/demo/seed", headers=hdr)
    s = client.get("/api/demo/status", headers=hdr).json()
    assert s["seeded"] is True and s["datasets"] == 3


def test_demo_rag_regression_detected(client, hdr):
    out = run_demo(client, hdr, app_type="rag", wait_seconds=30)
    assert out["comparison"]["verdict"] == "regression" and out["failing_trace"]["trace_id"]
    assert out["comparison"]["flips"]["pass_to_fail"] > 0


def test_full_demo_flow_through_public_api(client, hdr):
    out = run_demo(client, hdr, app_type="agent", wait_seconds=30)
    assert out["baseline"]["status"] == "completed" and out["candidate"]["status"] == "completed"
    assert out["comparison"]["verdict"] == "regression"
    assert out["regression_report_id"]
    assert out["failing_trace"]["root_cause"]["span_id"]
    assert out["failing_trace"]["trace_id"] == out["trace_lookup"]["trace_id"]
    assert out["dashboard"]["experiments"]["total"] == 2 and out["dashboard"]["regression_count"] == 1
    assert out["dashboard"]["data_source"] == "seeded_demo"
