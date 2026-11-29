"""AgentFlow adapter contract. The payload shape is an ASSUMED contract (documented), verified against a stub."""
from __future__ import annotations

import json

import httpx
import pytest

from agentlens.apps import agentflow
from agentlens.apps.agentflow import AdapterError, AgentFlowAdapter, map_agentflow_run
from agentlens.apps.registry import AdapterContext
from agentlens.domain import TestCaseData
from tests.helpers import exp_body, make_dataset

FIXTURE = {
    "run_id": "run_123", "workflow": "lead-qualification", "version": "1.4.0", "status": "completed",
    "decision": "qualified", "final_answer": "Lead acme is qualified for enterprise tier.",
    "steps": [
        {"id": "s1", "agent": "qualifier", "type": "agent", "name": "qualifier.run", "started_ms": 0, "duration_ms": 900,
         "status": "ok", "parent_id": None},
        {"id": "s2", "agent": "qualifier", "type": "llm", "name": "classify", "started_ms": 10, "duration_ms": 300,
         "status": "ok", "parent_id": "s1", "model": "gpt-x", "input_tokens": 100, "output_tokens": 20},
        {"id": "s3", "agent": "qualifier", "type": "tool", "name": "crm_lookup", "started_ms": 320, "duration_ms": 200,
         "status": "ok", "parent_id": "s1", "tool": {"name": "crm_lookup", "arguments": {"company": "acme"}, "result": {"employees": 900}}},
        {"id": "s4", "agent": "approver", "type": "approval", "name": "request_approval", "started_ms": 530, "duration_ms": 100,
         "status": "ok", "parent_id": "s1", "approval": {"granted": True}},
        {"id": "s5", "agent": "qualifier", "type": "tool", "name": "create_opportunity", "started_ms": 640, "duration_ms": 250,
         "status": "error", "parent_id": "s1", "tool": {"name": "create_opportunity", "arguments": {"company": "acme"}, "error": "HTTP 502"}},
    ],
}


def test_map_fixture_to_app_result():
    r = map_agentflow_run(FIXTURE)
    assert r.status == "ok" and r.output["decision"] == "qualified" and "qualified" in r.output["answer"]
    assert [t.name for t in r.tool_calls] == ["crm_lookup", "request_approval", "create_opportunity"]
    assert r.tool_calls[1].approved is True and r.tool_calls[2].status == "error" and r.tool_calls[2].error == "HTTP 502"
    assert r.tool_calls[0].arguments == {"company": "acme"}
    assert r.input_tokens == 100 and r.output_tokens == 20 and r.model_calls == 1 and r.latency_ms == 900
    kinds = [s.kind for s in r.steps]
    assert kinds == ["agent", "llm", "tool", "human_approval", "tool"]
    assert r.steps[1].parent == 0 and r.steps[0].parent is None and r.steps[4].status == "error"
    assert r.steps[0].attributes["agent_name"] == "qualifier" and r.steps[0].attributes["workflow_id"] == "run_123"


@pytest.mark.parametrize("mutate,msg", [
    (lambda p: p.pop("steps"), "steps"),
    (lambda p: p.update(status=None), "status"),
    (lambda p: p["steps"][0].pop("type"), "type"),
    (lambda p: p["steps"][0].update(type="teleport"), "unknown step type"),
    (lambda p: p["steps"][2].pop("tool"), "tool"),
    (lambda p: p["steps"][1].update(parent_id="ghost"), "parent"),
])
def test_mapper_rejects_malformed_payloads_with_clear_errors(mutate, msg):
    p = json.loads(json.dumps(FIXTURE))
    mutate(p)
    with pytest.raises(AdapterError) as e:
        map_agentflow_run(p)
    assert msg in str(e.value)


def stub_transport(payload=FIXTURE, status=200):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, json.loads(request.content or b"{}")))
        return httpx.Response(status, json=payload if status == 200 else {"detail": "boom"})

    return httpx.MockTransport(handler), seen


def test_adapter_posts_case_input_and_maps_response():
    transport, seen = stub_transport()
    a = AgentFlowAdapter(base_url="http://agentflow.stub", params={}, transport=transport)
    case = TestCaseData(id="c1", input={"lead": {"company": "acme"}}, expected_output={"answer": "qualified"})
    res = a.invoke(case, AdapterContext(seed=1))
    assert seen == [("POST", "/runs", {"input": {"lead": {"company": "acme"}}, "case_id": "c1"})]
    assert res.status == "ok" and res.output["decision"] == "qualified"


def test_adapter_http_error_becomes_error_result_or_exception():
    transport, _ = stub_transport(status=500)
    a = AgentFlowAdapter(base_url="http://agentflow.stub", params={}, transport=transport)
    case = TestCaseData(id="c1", input={}, expected_output={"answer": "x"})
    with pytest.raises(AdapterError):
        a.invoke(case, AdapterContext(seed=1))


def test_experiment_requires_configured_base_url(client, hdr):
    ds = make_dataset(client, hdr, "agent")
    r = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "agentflow"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "adapter_not_configured"


def test_end_to_end_with_stub_server(app, client, hdr, monkeypatch):
    app.state.settings.agentflow_base_url = "http://agentflow.stub"
    transport, seen = stub_transport()
    monkeypatch.setattr(agentflow, "DEFAULT_TRANSPORT", transport)
    cases = [{"id": "q1", "input": {"lead": {"company": "acme"}},
              "expected_output": {"answer": "qualified", "decision": "qualified"},
              "expected_tool_calls": [{"name": "crm_lookup", "arguments": {"company": "acme"}},
                                      {"name": "request_approval"}, {"name": "create_opportunity"}],
              "metadata": {"allowed_tools": ["crm_lookup", "request_approval", "create_opportunity"],
                           "approval_required_tools": ["create_opportunity"]}}]
    ds = make_dataset(client, hdr, "agent", name="af", cases=cases)
    e = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "agentflow")).json()
    assert e["status"] == "created"
    client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    done = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert done["status"] == "completed" and seen
    res = client.get(f"/api/experiments/{e['id']}/results", headers=hdr).json()["items"][0]
    assert res["scores"]["approval_compliance"]["score"] == 1.0
    assert res["scores"]["tool_execution_success"]["score"] == pytest.approx(2 / 3)
    t = client.get(f"/api/traces/{res['trace_id']}", headers=hdr).json()
    assert t["root_cause"]["tool_name"] == "create_opportunity" and t["root_cause"]["agent_name"] == "qualifier"


def test_adapter_error_is_recorded_per_case(app, client, hdr, monkeypatch):
    app.state.settings.agentflow_base_url = "http://agentflow.stub"
    bad = json.loads(json.dumps(FIXTURE))
    bad.pop("steps")
    transport, _ = stub_transport(bad)
    monkeypatch.setattr(agentflow, "DEFAULT_TRANSPORT", transport)
    cases = [{"id": "q1", "input": {}, "expected_output": {"answer": "x"}, "expected_tool_calls": [{"name": "a"}]}]
    ds = make_dataset(client, hdr, "agent", name="af2", cases=cases)
    e = client.post("/api/experiments", headers=hdr, json=exp_body(ds, "agentflow", run_config={"max_retries": 0})).json()
    client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    done = client.get(f"/api/experiments/{e['id']}", headers=hdr).json()
    assert done["status"] == "completed" and done["failed_cases"] == 1
    r = client.get(f"/api/experiments/{e['id']}/results", headers=hdr).json()["items"][0]
    assert r["status"] == "error" and "steps" in r["error"]
