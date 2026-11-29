"""Trace ingestion (OTLP JSON), correlation, query, privacy at ingest, run-produced traces."""
from __future__ import annotations

from tests.helpers import TID, make_dataset, otlp_payload, otlp_span, run_experiment

ROOT, LLM, TOOL = "00f067aa0ba902b7", "b7ad6b7169203331", "c3ad6b7169203332"


def three_spans(trace_id=TID, tool_status=2):
    return [
        otlp_span(trace_id, ROOT, "invoke_agent qualifier", 0, 1000, None, 1,
                  {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "qualifier",
                   "agentlens.application_id": "agentflow-demo", "agentlens.workflow_id": "wf-1"}),
        otlp_span(trace_id, LLM, "chat gpt-x", 100, 300, ROOT, 1,
                  {"gen_ai.operation.name": "chat", "gen_ai.provider.name": "openai", "gen_ai.request.model": "gpt-x",
                   "gen_ai.usage.input_tokens": 120, "gen_ai.usage.output_tokens": 30, "agentlens.cost_usd": 0.002}),
        otlp_span(trace_id, TOOL, "execute_tool crm_lookup", 450, 500, LLM, tool_status,
                  {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": "crm_lookup", "error.type": "TimeoutError",
                   "agentlens.retry_count": 2},
                  events=[{"name": "exception", "timeUnixNano": "1760000000600000000",
                           "attributes": [{"key": "exception.message", "value": {"stringValue": "crm timed out"}}]}]),
    ]


def ingest(client, hdr, spans, path="/v1/traces/ingest", **kw):
    return client.post(path, headers=hdr, json=otlp_payload(spans, **kw))


def test_ingest_three_spans_builds_tree_and_aggregates(client, hdr):
    r = ingest(client, hdr, three_spans())
    assert r.status_code == 200, r.text
    assert r.json()["accepted_spans"] == 3 and r.json()["rejected_spans"] == 0
    t = client.get(f"/api/traces/{TID}", headers=hdr).json()
    assert t["span_count"] == 3 and t["status"] == "error" and t["error_count"] == 1
    assert t["duration_ms"] == 1000 and t["name"] == "invoke_agent qualifier"
    assert t["application_id"] == "agentflow-demo" and t["workflow_id"] == "wf-1"
    assert t["input_tokens"] == 120 and t["output_tokens"] == 30 and t["source"] == "live"
    by = {s["span_id"]: s for s in t["spans"]}
    assert by[ROOT]["parent_span_id"] is None and by[LLM]["parent_span_id"] == ROOT and by[TOOL]["parent_span_id"] == LLM
    assert by[LLM]["kind"] == "llm" and by[LLM]["model_provider"] == "openai" and by[LLM]["model_name"] == "gpt-x"
    assert by[LLM]["cost_estimate"] == 0.002
    assert by[TOOL]["kind"] == "tool" and by[TOOL]["tool_name"] == "crm_lookup" and by[TOOL]["error_type"] == "TimeoutError"
    assert by[TOOL]["retry_count"] == 2 and by[TOOL]["status"] == "error"
    assert by[ROOT]["agent_name"] == "qualifier" and by[ROOT]["kind"] == "agent"
    assert by[TOOL]["start_offset_ms"] == 450 and by[TOOL]["duration_ms"] == 500
    assert by[TOOL]["events"][0]["name"] == "exception"


def test_alias_path_and_trace_root_cause(client, hdr):
    assert ingest(client, hdr, three_spans(), path="/v1/traces").status_code == 200
    t = client.get(f"/api/traces/{TID}", headers=hdr).json()
    rc = t["root_cause"]
    assert rc["span_id"] == TOOL and rc["tool_name"] == "crm_lookup" and rc["error_type"] == "TimeoutError"
    assert rc["agent_name"] == "qualifier"  # nearest ancestor agent responsible
    ok = ingest(client, hdr, three_spans("1" * 32, tool_status=1))
    assert ok.status_code == 200
    assert client.get(f"/api/traces/{'1' * 32}", headers=hdr).json()["root_cause"] is None


def test_ingest_is_idempotent(client, hdr):
    ingest(client, hdr, three_spans())
    before = client.get(f"/api/traces/{TID}", headers=hdr).json()
    ingest(client, hdr, three_spans())
    after = client.get(f"/api/traces/{TID}", headers=hdr).json()
    assert after["span_count"] == 3 and before["duration_ms"] == after["duration_ms"]
    assert client.get("/api/traces", headers=hdr).json()["total"] == 1


def test_out_of_order_and_split_batches(client, hdr):
    spans = three_spans()
    ingest(client, hdr, [spans[2]])  # child first
    ingest(client, hdr, [spans[1]])
    mid = client.get(f"/api/traces/{TID}", headers=hdr).json()
    assert mid["span_count"] == 2
    ingest(client, hdr, [spans[0]])
    t = client.get(f"/api/traces/{TID}", headers=hdr).json()
    assert t["span_count"] == 3 and t["name"] == "invoke_agent qualifier" and t["duration_ms"] == 1000


def test_partial_rejection(client, hdr):
    spans = three_spans()
    bad = otlp_span(TID, "aaaaaaaaaaaaaaaa", "bad", 500, 100, ROOT)
    bad["endTimeUnixNano"] = str(int(bad["startTimeUnixNano"]) - 1)
    r = ingest(client, hdr, spans[:2] + [bad]).json()
    assert r["accepted_spans"] == 2 and r["rejected_spans"] == 1
    assert "end" in r["errors"][0]["message"].lower()
    badid = otlp_span("xyz", "short", "bad", 0, 1)
    r = ingest(client, hdr, [badid]).json()
    assert r["accepted_spans"] == 0 and r["rejected_spans"] == 1
    assert client.get(f"/api/traces/{TID}", headers=hdr).json()["span_count"] == 2


def test_unsupported_body_422(client, hdr):
    r = client.post("/v1/traces/ingest", headers=hdr, json={"nope": 1})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_ingest_span_limit(app, client, hdr):
    app.state.settings.max_ingest_spans = 2
    r = ingest(client, hdr, three_spans())
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


def test_ingest_privacy_default_drops_content_and_redacts(client, hdr):
    sp = otlp_span(TID, ROOT, "chat", 0, 100, None, 1, {
        "gen_ai.operation.name": "chat", "gen_ai.prompt": "my card 4111 1111 1111 1111",
        "gen_ai.completion": "secret answer", "gen_ai.input.messages": "[...]", "user.email": "jane@example.com",
        "http.request.header.authorization": "Bearer abcdef123456", "gen_ai.request.model": "m"})
    r = ingest(client, hdr, [sp]).json()
    assert r["accepted_spans"] == 1 and r["redactions"] >= 1 and r["content_attributes_dropped"] == 3
    attrs = client.get(f"/api/traces/{TID}", headers=hdr).json()["spans"][0]["attributes"]
    assert "gen_ai.prompt" not in attrs and "gen_ai.completion" not in attrs and "gen_ai.input.messages" not in attrs
    assert attrs["user.email"] == "[REDACTED:email]"
    assert attrs["http.request.header.authorization"] == "[REDACTED:secret]"
    assert attrs["gen_ai.request.model"] == "m"
    raw = client.get(f"/api/traces/{TID}", headers=hdr).text
    assert "4111" not in raw and "jane@example.com" not in raw


def test_ingest_content_capture_enabled_still_redacts(app, client, hdr):
    app.state.settings.capture_content = True
    sp = otlp_span(TID, ROOT, "chat", 0, 100, None, 1, {"gen_ai.prompt": "mail jane@example.com about the order"})
    ingest(client, hdr, [sp])
    attrs = client.get(f"/api/traces/{TID}", headers=hdr).json()["spans"][0]["attributes"]
    assert attrs["gen_ai.prompt"] == "mail [REDACTED:email] about the order"


def test_event_attributes_are_redacted(client, hdr):
    sp = otlp_span(TID, ROOT, "x", 0, 10, None, 2, {}, events=[{"name": "exception", "timeUnixNano": "1760000000000000000",
                   "attributes": [{"key": "exception.message", "value": {"stringValue": "failed for bob@corp.io"}}]}])
    ingest(client, hdr, [sp])
    ev = client.get(f"/api/traces/{TID}", headers=hdr).json()["spans"][0]["events"][0]
    assert "bob@corp.io" not in str(ev)


def test_trace_tenant_isolation(client, org_a, org_b):
    ingest(client, org_a["headers"], three_spans())
    assert client.get(f"/api/traces/{TID}", headers=org_b["headers"]).status_code == 404
    assert client.get(f"/api/traces/{TID}/spans", headers=org_b["headers"]).status_code == 404
    assert client.get("/api/traces", headers=org_b["headers"]).json()["total"] == 0
    # same trace id may exist in another tenant independently
    ingest(client, org_b["headers"], three_spans(tool_status=1))
    assert client.get(f"/api/traces/{TID}", headers=org_b["headers"]).json()["status"] == "ok"
    assert client.get(f"/api/traces/{TID}", headers=org_a["headers"]).json()["status"] == "error"


def test_spans_endpoint_and_filters(client, hdr):
    for i in range(12):
        tid = f"{i + 1:032x}"
        status = 2 if i % 4 == 0 else 1
        sp = [otlp_span(tid, ROOT, f"run-{i}", i * 1000, 100 + i * 50, None, status,
                        {"agentlens.application_id": "app-a" if i < 8 else "app-b", "gen_ai.agent.name": "qual" if i % 2 == 0 else "router",
                         "gen_ai.operation.name": "invoke_agent" if i % 3 else "chat"}),
              otlp_span(tid, LLM, "child", i * 1000 + 10, 20, ROOT, 1, {"gen_ai.operation.name": "chat"})]
        assert ingest(client, hdr, sp).status_code == 200
    g = lambda q: client.get(f"/api/traces?{q}", headers=hdr).json()
    assert g("")["total"] == 12
    assert g("status=error")["total"] == 3
    assert g("application_id=app-b")["total"] == 4
    assert g("agent=router")["total"] == 6
    assert g("operation=chat")["total"] == 12  # child spans carry chat
    assert g("min_duration_ms=500")["total"] == len([i for i in range(12) if 100 + i * 50 >= 500])
    assert g(f"trace_id={6:032x}")["total"] == 1 and g("trace_id=" + "f" * 32)["total"] == 0
    assert g("since=2025-10-09T08:53:00Z")["total"] == 12 and g("since=2099-01-01T00:00:00Z")["total"] == 0
    pages = [g(f"limit=5&offset={o}")["items"] for o in (0, 5, 10)]
    ids = [t["trace_id"] for p in pages for t in p]
    assert len(ids) == 12 == len(set(ids))
    spans = client.get(f"/api/traces/{1:032x}/spans", headers=hdr).json()
    assert spans["total"] == 2 and spans["items"][0]["span_id"] == ROOT
    assert client.get("/api/traces?limit=0", headers=hdr).status_code == 422


def test_experiment_run_produces_correlated_traces(client, hdr):
    ds = make_dataset(client, hdr, "agent")
    e = run_experiment(client, hdr, ds, accuracy=0.3)
    res = client.get(f"/api/experiments/{e['id']}/results?limit=100", headers=hdr).json()["items"]
    assert len(res) == 40
    lst = client.get(f"/api/traces?experiment_id={e['id']}&limit=200", headers=hdr).json()
    assert lst["total"] == 40 and all(t["origin"] == "experiment" and t["source"] == "seeded_demo" for t in lst["items"])
    # failed case -> trace -> evaluation linkage both ways
    failed = next(r for r in res if not r["passed"])
    t = client.get(f"/api/traces/{failed['trace_id']}", headers=hdr).json()
    assert t["evaluation"]["experiment_id"] == e["id"] and t["evaluation"]["case_id"] == failed["case_id"]
    assert t["evaluation"]["passed"] is False and "tool_selection" in t["evaluation"]["scores"]
    kinds = {s["kind"] for s in t["spans"]}
    assert {"agent", "llm", "tool"} <= kinds
    roots = [s for s in t["spans"] if s["parent_span_id"] is None]
    assert len(roots) == 1 and roots[0]["kind"] == "workflow"
    ids = {s["span_id"] for s in t["spans"]}
    assert all(s["parent_span_id"] in ids for s in t["spans"] if s["parent_span_id"])
    assert all(s["start_offset_ms"] >= 0 and s["duration_ms"] >= 0 for s in t["spans"])
    assert t["application_id"] and t["workflow_id"]
    # a tool failure is attributable
    errs = [client.get(f"/api/traces/{r['trace_id']}", headers=hdr).json() for r in res if any(
        c.get("status") == "error" for c in r["tool_calls"])]
    assert errs and errs[0]["root_cause"]["tool_name"] and errs[0]["status"] == "error"


def test_experiment_traces_are_metadata_only_by_default(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    e = run_experiment(client, hdr, ds)
    tid = client.get(f"/api/experiments/{e['id']}/results?limit=1", headers=hdr).json()["items"][0]["trace_id"]
    txt = client.get(f"/api/traces/{tid}", headers=hdr).text
    assert "gen_ai.prompt" not in txt and "What is" not in txt and "question" not in txt.lower().replace("gen_ai", "")


def test_experiment_traces_capture_content_when_enabled_with_redaction(app, client, hdr):
    app.state.settings.capture_content = True
    cases = [{"id": "p1", "input": {"question": "Email me at jane@example.com what is 2+2?"}, "expected_output": {"answer": "4"}}]
    ds = make_dataset(client, hdr, "llm", name="pii", cases=cases)
    e = run_experiment(client, hdr, ds)
    tid = client.get(f"/api/experiments/{e['id']}/results", headers=hdr).json()["items"][0]["trace_id"]
    txt = client.get(f"/api/traces/{tid}", headers=hdr).text
    assert "jane@example.com" not in txt and "[REDACTED:email]" in txt


def test_retention_purges_old_traces(app, client, hdr):
    from agentlens.telemetry.retention import purge_expired
    ingest(client, hdr, three_spans())  # timestamps in 2025
    ingest(client, hdr, three_spans("2" * 32))
    with app.state.session_factory() as s:
        n = purge_expired(s, retention_days=30, now=None)
        s.commit()
    assert n == 2
    assert client.get("/api/traces", headers=hdr).json()["total"] == 0
