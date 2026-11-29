"""Dashboard summary is derived from persisted data; alerts evaluate persisted data."""
from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import text

from tests.helpers import TID, make_dataset, otlp_payload, otlp_span, run_experiment


def summary(client, hdr, **q):
    qs = "&".join(f"{k}={v}" for k, v in q.items())
    r = client.get(f"/api/dashboard/summary?{qs}", headers=hdr)
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_database_shows_zeros_not_fake_numbers(client, hdr):
    s = summary(client, hdr)
    assert s["data_source"] == "empty"
    assert s["experiments"]["total"] == 0 and s["datasets"] == 0 and s["applications"] == 0
    assert s["avg_quality_score"] is None and s["hallucination_rate"] is None
    assert s["traces"]["total"] == 0 and s["traces"]["p95_ms"] is None and s["traces"]["error_rate"] is None
    assert s["llm_requests"] == 0 and s["regression_count"] == 0 and s["active_alerts"] == 0
    assert s["estimated_cost_usd"] is None and s["recent_experiments"] == [] and s["recent_regressions"] == []
    assert s["source_breakdown"] == {"live": 0, "seeded_demo": 0}
    assert s["traces"]["source_breakdown"] == {"live": 0, "seeded_demo": 0}


def test_summary_matches_independent_sql(app, client, hdr):
    llm, rag = make_dataset(client, hdr, "llm"), make_dataset(client, hdr, "rag")
    b = run_experiment(client, hdr, rag, accuracy=1.0, name="b")
    c = run_experiment(client, hdr, rag, accuracy=0.4, name="c", baseline_experiment_id=b["id"])
    l = run_experiment(client, hdr, llm, accuracy=0.8, name="l")
    client.post("/v1/traces/ingest", headers=hdr, json=otlp_payload([
        otlp_span(TID, "00f067aa0ba902b7", "live-run", 0, 400, None, 2,
                  {"gen_ai.operation.name": "chat", "gen_ai.usage.input_tokens": 10, "gen_ai.usage.output_tokens": 5})]))
    s = summary(client, hdr)
    with app.state.session_factory() as ses:
        q = lambda sql, **p: ses.execute(text(sql), p).scalar()
        assert s["experiments"]["total"] == q("select count(*) from experiments") == 3
        assert s["experiments"]["by_status"] == {"completed": 3}
        assert s["datasets"] == q("select count(*) from datasets") == 2
        assert s["traces"]["total"] == q("select count(*) from traces") == 40 * 3 + 1
        assert s["traces"]["source_breakdown"] == {
            "live": q("select count(*) from traces where source='live'"),
            "seeded_demo": q("select count(*) from traces where source='seeded_demo'"),
        }
        err = q("select count(*) from traces where status='error'")
        assert s["traces"]["error_rate"] == pytest.approx(err / s["traces"]["total"])
        pr = [q("select value from experiment_metrics where experiment_id=:e and name='pass_rate'", e=x["id"]) for x in (b, c, l)]
        assert s["avg_quality_score"] == pytest.approx(sum(pr) / 3)
        hr = [q("select value from experiment_metrics where experiment_id=:e and name='hallucination'", e=x["id"]) for x in (b, c)]
        assert s["hallucination_rate"] == pytest.approx(sum(hr) / 2)
        calls = q("select coalesce(sum(value),0) from experiment_metrics where name='model_calls'")
        llm_spans = q("select count(*) from spans where kind='llm' and trace_pk in (select id from traces where origin='ingest')")
        assert s["llm_requests"] == int(calls) + llm_spans
        lat = sorted(r[0] for r in ses.execute(text("select duration_ms from traces")).all())
        import math
        assert s["traces"]["p95_ms"] == lat[math.ceil(0.95 * len(lat)) - 1]
        assert s["regression_count"] == q("select count(*) from regression_reports where verdict='regression'") == 1
    assert s["data_source"] == "mixed" and s["source_breakdown"]["live"] >= 1 and s["source_breakdown"]["seeded_demo"] >= 3
    assert s["recent_experiments"][0]["id"] == l["id"]
    assert s["recent_regressions"][0]["candidate_experiment_id"] == c["id"]
    assert s["applications"] >= 1


def test_summary_tenant_scoped_and_window(client, org_a, org_b):
    ds = make_dataset(client, org_a["headers"], "llm")
    run_experiment(client, org_a["headers"], ds)
    assert summary(client, org_b["headers"])["experiments"]["total"] == 0
    assert summary(client, org_a["headers"], window_days=1)["experiments"]["total"] == 1
    assert summary(client, org_a["headers"], since="2099-01-01T00:00:00Z")["experiments"]["total"] == 0


def test_cost_only_when_pricing_configured(app, client, hdr):
    app.state.settings.pricing = {"mock-model": {"input_per_1k": 1.0, "output_per_1k": 2.0}}
    ds = make_dataset(client, hdr, "llm")
    e = run_experiment(client, hdr, ds)
    cost = next(m for m in e["metrics"] if m["name"] == "estimated_cost_usd")["value"]
    assert cost is not None and cost > 0
    cps = next(m for m in e["metrics"] if m["name"] == "cost_per_successful_task")["value"]
    assert cps == pytest.approx(cost / 40)
    assert summary(client, hdr)["estimated_cost_usd"] == pytest.approx(cost)


def test_metrics_endpoint_is_derived(client, hdr):
    assert client.get("/api/metrics", headers=hdr).json()["items"] == []
    ds = make_dataset(client, hdr, "llm")
    e = run_experiment(client, hdr, ds)
    items = client.get(f"/api/metrics?experiment_id={e['id']}", headers=hdr).json()["items"]
    assert {m["name"] for m in items} >= {"exact_match", "pass_rate", "p95_latency_ms"}
    assert client.get("/api/metrics?experiment_id=nope", headers=hdr).status_code in (200, 404)


# ------------------------------------------------------------------ alerts
NOW = datetime(2025, 10, 9, 9, 0, tzinfo=UTC).isoformat()


def seed_error_traces(client, hdr, n_err, n_ok):
    for i in range(n_err + n_ok):
        tid = f"{i + 1:032x}"
        status = 2 if i < n_err else 1
        client.post("/v1/traces/ingest", headers=hdr, json=otlp_payload([
            otlp_span(tid, "00f067aa0ba902b7", "r", i * 1000, 500, None, status, {"agentlens.application_id": "a"}),
            otlp_span(tid, "00f067aa0ba902b8", "tool", i * 1000 + 5, 50, "00f067aa0ba902b7", status,
                      {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": "crm"})]))


def rule(**kw):
    base = {"name": "errors", "metric": "trace_error_rate", "operator": ">", "threshold": 0.3, "window_minutes": 60 * 24 * 365 * 5,
            "min_samples": 5, "severity": "high", "cooldown_minutes": 30}
    base.update(kw)
    return base


def test_alert_rule_crud_validation(client, hdr):
    r = client.post("/api/alerts/rules", headers=hdr, json=rule())
    assert r.status_code == 201 and r.json()["notification_status"] == "in_app_only"
    assert client.get("/api/alerts/rules", headers=hdr).json()["total"] == 1
    assert client.post("/api/alerts/rules", headers=hdr, json=rule(metric="bogus")).status_code == 422
    assert client.post("/api/alerts/rules", headers=hdr, json=rule(operator="~")).status_code == 422
    assert client.post("/api/alerts/rules", headers=hdr, json=rule(min_samples=0)).status_code == 422


def test_alert_fires_only_with_min_samples_and_threshold(client, hdr):
    seed_error_traces(client, hdr, n_err=2, n_ok=2)  # 4 traces, 50% errors
    client.post("/api/alerts/rules", headers=hdr, json=rule())
    r = client.post("/api/alerts/evaluate", headers=hdr, json={"now": "2025-10-10T00:00:00Z"}).json()
    assert r["fired"] == 0 and r["rules"][0]["state"] == "insufficient_samples" and r["rules"][0]["samples"] == 4
    seed_error_traces(client, hdr, n_err=0, n_ok=0)
    for i in range(10, 16):
        client.post("/v1/traces/ingest", headers=hdr, json=otlp_payload([
            otlp_span(f"{i:032x}", "00f067aa0ba902b7", "r", 0, 10, None, 1)]))
    r = client.post("/api/alerts/evaluate", headers=hdr, json={"now": "2025-10-10T00:00:00Z"}).json()
    assert r["rules"][0]["state"] == "ok" and r["fired"] == 0 and r["rules"][0]["value"] == pytest.approx(2 / 10)


def test_alert_fires_with_cooldown_and_resolution(client, hdr):
    seed_error_traces(client, hdr, n_err=6, n_ok=4)
    rid = client.post("/api/alerts/rules", headers=hdr, json=rule()).json()["id"]
    r = client.post("/api/alerts/evaluate", headers=hdr, json={"now": "2025-10-10T00:00:00Z"}).json()
    assert r["fired"] == 1 and r["rules"][0]["state"] == "firing" and r["rules"][0]["value"] == pytest.approx(0.6)
    events = client.get("/api/alerts?status=active", headers=hdr).json()
    assert events["total"] == 1
    ev = events["items"][0]
    assert ev["rule_id"] == rid and ev["severity"] == "high" and ev["value"] == pytest.approx(0.6) and ev["threshold"] == 0.3
    assert ev["samples"] == 10 and ev["notification_status"] == "in_app_only" and ev["status"] == "active"
    r2 = client.post("/api/alerts/evaluate", headers=hdr, json={"now": "2025-10-10T00:10:00Z"}).json()
    assert r2["fired"] == 0 and r2["rules"][0]["state"] == "cooldown"
    assert client.get("/api/alerts", headers=hdr).json()["total"] == 1
    r3 = client.post("/api/alerts/evaluate", headers=hdr, json={"now": "2025-10-10T01:00:00Z"}).json()
    assert r3["fired"] == 1
    assert client.post(f"/api/alerts/{ev['id']}/resolve", headers=hdr).json()["status"] == "resolved"
    assert client.get("/api/alerts?status=resolved", headers=hdr).json()["total"] == 1
    assert summary(client, hdr)["active_alerts"] == 1


def test_alert_on_experiment_quality_and_hallucination(client, hdr):
    rag = make_dataset(client, hdr, "rag")
    run_experiment(client, hdr, rag, accuracy=0.3, name="bad")
    client.post("/api/alerts/rules", headers=hdr, json=rule(name="quality", metric="experiment_pass_rate", operator="<",
                threshold=0.9, min_samples=1))
    client.post("/api/alerts/rules", headers=hdr, json=rule(name="hall", metric="experiment_hallucination_rate", operator=">",
                threshold=0.05, min_samples=1, severity="critical"))
    r = client.post("/api/alerts/evaluate", headers=hdr, json={"now": datetime.now(UTC).isoformat()}).json()
    assert r["fired"] == 2
    sev = {e["metric"]: e["severity"] for e in client.get("/api/alerts", headers=hdr).json()["items"]}
    assert sev["experiment_hallucination_rate"] == "critical"


def test_webhook_notification(app, client, hdr, monkeypatch):
    from agentlens.alerts import service
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200)

    monkeypatch.setattr(service, "WEBHOOK_TRANSPORT", httpx.MockTransport(handler))
    seed_error_traces(client, hdr, n_err=6, n_ok=4)
    client.post("/api/alerts/rules", headers=hdr, json=rule(webhook_url="http://hooks.local/agentlens"))
    client.post("/api/alerts/evaluate", headers=hdr, json={"now": "2025-10-10T00:00:00Z"})
    assert len(calls) == 1 and calls[0].url.host == "hooks.local"
    body = calls[0].read().decode()
    assert "trace_error_rate" in body and "api_key" not in body.lower()
    ev = client.get("/api/alerts", headers=hdr).json()["items"][0]
    assert ev["notification_status"] == "webhook_sent"


def test_webhook_failure_recorded_not_raised(app, client, hdr, monkeypatch):
    from agentlens.alerts import service

    monkeypatch.setattr(service, "WEBHOOK_TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(500)))
    seed_error_traces(client, hdr, n_err=6, n_ok=4)
    client.post("/api/alerts/rules", headers=hdr, json=rule(webhook_url="http://hooks.local/x"))
    r = client.post("/api/alerts/evaluate", headers=hdr, json={"now": "2025-10-10T00:00:00Z"})
    assert r.status_code == 200
    assert client.get("/api/alerts", headers=hdr).json()["items"][0]["notification_status"] == "webhook_failed"


def test_alerts_tenant_scoped(client, org_a, org_b):
    seed_error_traces(client, org_a["headers"], n_err=6, n_ok=4)
    client.post("/api/alerts/rules", headers=org_a["headers"], json=rule())
    client.post("/api/alerts/evaluate", headers=org_a["headers"], json={"now": "2025-10-10T00:00:00Z"})
    assert client.get("/api/alerts", headers=org_b["headers"]).json()["total"] == 0
    assert client.get("/api/alerts/rules", headers=org_b["headers"]).json()["total"] == 0
