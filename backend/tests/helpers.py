"""Test data builders shared across API tests."""
from __future__ import annotations

from typing import Any

from agentlens.seed import load_seed

SEED_NAMES = {"llm": "llm_basic", "rag": "rag_support", "agent": "agent_workflows"}
ADAPTERS = {"llm": "mock-llm", "rag": "mock-rag", "agent": "mock-agent"}


def seed_cases(app_type: str) -> list[dict[str, Any]]:
    return load_seed(SEED_NAMES[app_type])


def make_dataset(client, hdr, app_type="llm", name=None, cases=None, source="seeded_demo") -> dict[str, Any]:
    r = client.post("/api/datasets", headers=hdr, json={
        "name": name or f"seed-{app_type}", "application_type": app_type,
        "cases": cases if cases is not None else seed_cases(app_type), "source": source})
    assert r.status_code == 201, r.text
    return r.json()


def exp_body(dataset, adapter, accuracy=1.0, name="exp", **extra) -> dict[str, Any]:
    params = {"accuracy": accuracy, **extra.pop("params", {})}
    body = {"name": name, "dataset_id": dataset["id"],
            "application": {"adapter": adapter, "label": f"{adapter}-{accuracy}", "model": "mock-model",
                            "prompt_version": "p1", "params": params},
            "seed": 7, "source": "seeded_demo"}
    body.update(extra)
    return body


def create_experiment(client, hdr, dataset, adapter, accuracy=1.0, name="exp", **extra) -> dict[str, Any]:
    r = client.post("/api/experiments", headers=hdr, json=exp_body(dataset, adapter, accuracy, name, **extra))
    assert r.status_code == 201, r.text
    return r.json()


def run_experiment(client, hdr, dataset, adapter=None, accuracy=1.0, name="exp", **extra) -> dict[str, Any]:
    adapter = adapter or ADAPTERS[dataset["application_type"]]
    e = create_experiment(client, hdr, dataset, adapter, accuracy, name, **extra)
    r = client.post(f"/api/experiments/{e['id']}/run", headers=hdr)
    assert r.status_code == 202, r.text
    return client.get(f"/api/experiments/{e['id']}", headers=hdr).json()


def metric(exp: dict[str, Any], name: str):
    for m in exp["metrics"]:
        if m["name"] == name:
            return m["value"]
    raise KeyError(name)


def span_attr(key: str, value) -> dict[str, Any]:
    if isinstance(value, bool):
        v = {"boolValue": value}
    elif isinstance(value, int):
        v = {"intValue": str(value)}
    elif isinstance(value, float):
        v = {"doubleValue": value}
    else:
        v = {"stringValue": str(value)}
    return {"key": key, "value": v}


T0 = 1_760_000_000_000_000_000  # ns


def otlp_span(trace_id: str, span_id: str, name: str, start_ms: int, dur_ms: int, parent: str | None = None,
              status: int = 1, attrs: dict | None = None, events: list | None = None) -> dict[str, Any]:
    s = {"traceId": trace_id, "spanId": span_id, "name": name,
         "startTimeUnixNano": str(T0 + start_ms * 1_000_000),
         "endTimeUnixNano": str(T0 + (start_ms + dur_ms) * 1_000_000),
         "status": {"code": status}, "attributes": [span_attr(k, v) for k, v in (attrs or {}).items()]}
    if parent:
        s["parentSpanId"] = parent
    if events:
        s["events"] = events
    return s


def otlp_payload(spans: list[dict[str, Any]], service: str = "agentflow-demo", resource_attrs: dict | None = None):
    attrs = {"service.name": service, **(resource_attrs or {})}
    return {"resourceSpans": [{"resource": {"attributes": [span_attr(k, v) for k, v in attrs.items()]},
                               "scopeSpans": [{"scope": {"name": "test"}, "spans": spans}]}]}


TID = "0af7651916cd43dd8448eb211c80319c"
