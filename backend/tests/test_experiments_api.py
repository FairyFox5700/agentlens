"""Experiment lifecycle, immutability pinning, retries, cancellation, determinism."""
from __future__ import annotations

import pytest

from agentlens.runner.executor import execute_experiment
from tests.helpers import create_experiment, exp_body, make_dataset, metric, run_experiment, seed_cases


def test_applications_register_and_versions(client, hdr):
    r = client.post("/api/applications", headers=hdr, json={
        "name": "support-bot", "application_type": "rag", "description": "d",
        "version": {"label": "v1", "adapter": "mock-rag", "model": "m", "prompt_version": "p1", "params": {"accuracy": 1.0}}})
    assert r.status_code == 201, r.text
    app_id = r.json()["id"]
    assert r.json()["versions"][0]["label"] == "v1"
    r = client.post(f"/api/applications/{app_id}/versions", headers=hdr, json={
        "label": "v2-degraded", "adapter": "mock-rag", "model": "m", "prompt_version": "p2", "params": {"accuracy": 0.4}})
    assert r.status_code == 201
    lst = client.get("/api/applications", headers=hdr).json()
    assert lst["total"] == 1 and len(lst["items"][0]["versions"]) == 2
    assert client.post("/api/applications", headers=hdr, json={"name": "support-bot", "application_type": "rag"}).status_code == 409


def test_experiment_from_registered_application_version(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    app = client.post("/api/applications", headers=hdr, json={
        "name": "qa", "application_type": "llm",
        "version": {"label": "v1", "adapter": "mock-llm", "model": "mock", "prompt_version": "p1", "params": {"accuracy": 1.0}}}).json()
    vid = app["versions"][0]["id"]
    r = client.post("/api/experiments", headers=hdr, json={"name": "e", "dataset_id": ds["id"], "application_version_id": vid})
    assert r.status_code == 201, r.text
    assert r.json()["app_config"]["adapter"] == "mock-llm" and r.json()["application_id"] == app["id"]


def test_lifecycle_created_queued_completed_with_metrics(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    e = create_experiment(client, hdr, ds, "mock-llm", 1.0)
    assert e["status"] == "created" and e["total_cases"] == 40 and e["dataset_version"] == 1
    r = client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    assert r.status_code == 202 and r.json()["status"] == "queued"
    done = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert done["status"] == "completed" and done["completed_cases"] == 40 and done["failed_cases"] == 0
    assert done["started_at"] and done["finished_at"] and len(done["results_digest"]) == 64
    assert metric(done, "exact_match") == 1.0 and metric(done, "pass_rate") == 1.0
    assert metric(done, "token_f1") == 1.0
    names = {m["name"] for m in done["metrics"]}
    assert {"success_rate", "failure_rate", "timeout_rate", "retry_rate", "avg_latency_ms", "p50_latency_ms",
            "p95_latency_ms", "p99_latency_ms", "input_tokens_total", "output_tokens_total", "total_tokens",
            "model_calls", "estimated_cost_usd", "cost_per_successful_task"} <= names
    assert metric(done, "estimated_cost_usd") is None  # no pricing configured: never invented
    res = client.get(f"/api/experiments/{e['id']}/results?limit=100", headers=hdr).json()
    assert res["total"] == 40 and all(x["trace_id"] for x in res["items"])


def test_run_twice_is_conflict(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    e = run_experiment(client, hdr, ds)
    r = client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_state"


def test_reproducible_digest_independent_of_workers(client, hdr):
    ds = make_dataset(client, hdr, "rag")
    a = run_experiment(client, hdr, ds, accuracy=0.6, name="a", run_config={"workers": 1})
    b = run_experiment(client, hdr, ds, accuracy=0.6, name="b", run_config={"workers": 4})
    c = run_experiment(client, hdr, ds, accuracy=0.6, name="c", seed=99)
    assert a["results_digest"] == b["results_digest"]
    assert a["results_digest"] != c["results_digest"]
    for m in a["metrics"]:
        if m["kind"] in ("deterministic", "summary"):
            assert metric(b, m["name"]) == m["value"]


def test_dataset_version_is_pinned(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    e = create_experiment(client, hdr, ds, "mock-llm")
    cases = seed_cases("llm")[:10]
    r = client.post(f"/api/datasets/{ds['id']}/versions", headers=hdr, json={"cases": cases, "note": "shrink"})
    assert r.status_code == 201
    client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    done = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert done["dataset_version"] == 1 and done["completed_cases"] == 40
    e2 = create_experiment(client, hdr, ds, "mock-llm", name="latest")
    assert e2["dataset_version"] == 2 and e2["total_cases"] == 10
    e3 = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "mock-llm", dataset_version=1, name="pinned")).json()
    assert e3["dataset_version"] == 1 and e3["total_cases"] == 40


def test_manual_mode_queue_then_cancel(app, client, hdr):
    app.state.settings.execution_mode = "manual"
    ds = make_dataset(client, hdr, "llm")
    e = create_experiment(client, hdr, ds, "mock-llm")
    assert client.post(f"/api/experiments/{e['id']}/run", headers=hdr).json()["status"] == "queued"
    r = client.post(f"/api/experiments/{e['id']}/cancel", headers=hdr)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.post(f"/api/experiments/{e['id']}/run", headers=hdr).status_code == 409
    assert client.post(f"/api/experiments/{e['id']}/cancel", headers=hdr).status_code == 409


def test_cancel_during_run_keeps_partial_results(app, client, hdr):
    app.state.settings.execution_mode = "manual"
    ds = make_dataset(client, hdr, "llm")
    e = create_experiment(client, hdr, ds, "mock-llm", run_config={"workers": 1, "batch_size": 5})
    client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    seen = []

    def after_batch(done: int) -> None:
        seen.append(done)
        if done >= 10:
            client.post(f"/api/experiments/{e['id']}/cancel", headers=hdr)

    execute_experiment(app.state.session_factory, app.state.settings, e["id"], after_batch=after_batch)
    final = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert final["status"] == "cancelled"
    assert 10 <= final["completed_cases"] < 40
    assert client.get(f"/api/experiments/{e['id']}/results", headers=hdr).json()["total"] == final["completed_cases"]
    assert metric(final, "pass_rate") == 1.0  # partial aggregates computed on the completed cases
    assert final["partial"] is True


def test_duplicate_delivery_is_noop(app, client, hdr):
    app.state.settings.execution_mode = "manual"
    ds = make_dataset(client, hdr, "llm")
    e = create_experiment(client, hdr, ds, "mock-llm")
    client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    assert execute_experiment(app.state.session_factory, app.state.settings, e["id"]) is True
    first = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert execute_experiment(app.state.session_factory, app.state.settings, e["id"]) is False
    second = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert first["attempts"] == second["attempts"] == 1 and first["results_digest"] == second["results_digest"]
    assert client.get(f"/api/experiments/{e['id']}/results?limit=200", headers=hdr).json()["total"] == 40


def test_retry_policy_recovers_transient_failures(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    e = run_experiment(client, hdr, ds, params={"fail_first_attempts": 1}, run_config={"max_retries": 2})
    assert e["failed_cases"] == 0 and metric(e, "retry_rate") == 1.0 and metric(e, "success_rate") == 1.0
    res = client.get(f"/api/experiments/{e['id']}/results", headers=hdr).json()["items"]
    assert all(r["retries"] == 1 for r in res)


def test_failures_recorded_without_aborting_run_and_retry_failed(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    bad = [c["id"] for c in seed_cases("llm")[:3]]
    e = run_experiment(client, hdr, ds, params={"fail_case_ids": bad, "fail_until_run_attempt": 2},
                       run_config={"max_retries": 1})
    assert e["status"] == "completed" and e["failed_cases"] == 3 and e["completed_cases"] == 40
    assert metric(e, "failure_rate") == pytest.approx(3 / 40) and metric(e, "pass_rate") == pytest.approx(37 / 40)
    failed = client.get(f"/api/experiments/{e['id']}/results?status=error", headers=hdr).json()
    assert {r["case_id"] for r in failed["items"]} == set(bad) and failed["items"][0]["error"]
    r = client.post(f"/api/experiments/{e['id']}/retry-failed", headers=hdr)
    assert r.status_code == 202
    e2 = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert e2["failed_cases"] == 0 and e2["status"] == "completed" and e2["attempts"] == 2
    assert metric(e2, "pass_rate") == 1.0
    assert client.post(f"/api/experiments/{e['id']}/retry-failed", headers=hdr).status_code == 409  # nothing to retry


def test_timeouts_are_counted(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    e = run_experiment(client, hdr, ds, params={"base_latency_ms": 5000}, run_config={"timeout_ms": 1000})
    assert metric(e, "timeout_rate") == 1.0 and metric(e, "pass_rate") == 0.0 and e["failed_cases"] == 40


def test_validation_errors(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    rag = make_dataset(client, hdr, "rag")
    b = exp_body(ds, "mock-rag")
    r = client.post("/api/experiments", headers=hdr, json=b)
    assert r.status_code == 422 and r.json()["error"]["code"] == "adapter_mismatch"
    r = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "no-such-adapter"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_adapter"
    r = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "mock-llm", evaluation={"metrics": ["bogus"]}))
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_metric"
    r = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "mock-llm", evaluation={"metrics": ["recall_at_k"]}))
    assert r.status_code == 422 and r.json()["error"]["code"] == "metric_not_applicable"
    r = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "mock-llm", run_config={"workers": 0}))
    assert r.status_code == 422
    r = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "agentflow"))
    assert r.status_code == 422 and r.json()["error"]["code"] in ("adapter_not_configured", "adapter_mismatch")
    assert rag["application_type"] == "rag"


def test_tenant_isolation_experiments(client, org_a, org_b):
    ds = make_dataset(client, org_a["headers"], "llm")
    e = run_experiment(client, org_a["headers"], ds)
    assert client.get(f"/api/experiments/{e['id']}", headers=org_b["headers"]).status_code == 404
    assert client.get(f"/api/experiments/{e['id']}/results", headers=org_b["headers"]).status_code == 404
    assert client.post(f"/api/experiments/{e['id']}/cancel", headers=org_b["headers"]).status_code == 404
    assert client.get("/api/experiments", headers=org_b["headers"]).json()["total"] == 0
    ds_b = make_dataset(client, org_b["headers"], "llm", name="x")
    r = client.post("/api/experiments", headers=org_b["headers"], json=exp_body(ds, "mock-llm"))
    assert r.status_code == 404  # cannot reference another tenant's dataset
    assert ds_b


def test_results_filter_and_pagination(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    e = run_experiment(client, hdr, ds, accuracy=0.5)
    allr = client.get(f"/api/experiments/{e['id']}/results?limit=100", headers=hdr).json()
    failed = client.get(f"/api/experiments/{e['id']}/results?passed=false&limit=100", headers=hdr).json()
    assert 0 < failed["total"] < 40 and all(not x["passed"] for x in failed["items"])
    p1 = client.get(f"/api/experiments/{e['id']}/results?limit=15&offset=0", headers=hdr).json()["items"]
    p2 = client.get(f"/api/experiments/{e['id']}/results?limit=15&offset=15", headers=hdr).json()["items"]
    assert len({x["case_id"] for x in p1 + p2}) == 30 and allr["total"] == 40
    first = allr["items"][0]
    assert {"metric_name", "score", "passed", "reasoning", "evidence", "metadata"} <= set(next(iter(first["scores"].values())))


def test_saved_evaluator_definitions(client, hdr):
    r = client.post("/api/evaluators", headers=hdr, json={
        "name": "strict-llm", "application_type": "llm", "metrics": ["exact_match", "token_f1"], "gate": ["exact_match"]})
    assert r.status_code == 201, r.text
    ev = client.get("/api/evaluators", headers=hdr).json()
    assert any(e["evaluator_id"] == "exact_match" for e in ev["builtin"])
    assert any(e["name"] == "strict-llm" for e in ev["custom"])
    ds = make_dataset(client, hdr, "llm")
    e = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "mock-llm", evaluator_id=r.json()["id"])).json()
    assert e["eval_config"]["metrics"] == ["exact_match", "token_f1"]
    bad = client.post("/api/evaluators", headers=hdr, json={"name": "x", "application_type": "llm", "metrics": ["nope"]})
    assert bad.status_code == 422
    assert client.get("/api/metrics", headers=hdr).status_code == 200
