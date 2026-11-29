"""Turn an application execution into a trace via the same normalization path as OTLP ingest."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from agentlens.domain import AppResult
from agentlens.telemetry.traces import NormSpan, deterministic_ids

ATTR_MAP = {"operation": "gen_ai.operation.name", "model_provider": "gen_ai.provider.name",
            "input_tokens": "gen_ai.usage.input_tokens", "output_tokens": "gen_ai.usage.output_tokens",
            "agent_name": "gen_ai.agent.name", "tool_name": "gen_ai.tool.name", "error_type": "error.type"}
KIND_ATTR = {"workflow": "workflow"}


def build_case_trace(*, experiment_id: str, case_id: str, result: AppResult | None, status: str, error: str | None,
                     application_id: str, model: str, started: datetime, org_resource: dict[str, Any],
                     retries: int, latency_ms: int) -> list[NormSpan]:
    steps = result.steps if result else []
    tid, sids = deterministic_ids(experiment_id, case_id, len(steps) + 1)
    root_id = sids[0]
    dur = max(latency_ms, max((s.start_offset_ms + s.duration_ms for s in steps), default=0))
    res = {"service.name": application_id, "agentlens.application_id": application_id, **org_resource}
    root_status = "ok" if status == "ok" else "error"
    root = NormSpan(
        tid, root_id, None, f"eval {case_id}", started, started + timedelta(milliseconds=dur), root_status,
        None if status == "ok" else (error or status),
        {"agentlens.span.kind": "workflow", "agentlens.workflow_id": f"{experiment_id}:{case_id}",
         "agentlens.application_id": application_id, "agentlens.retry_count": retries,
         **({"error.type": "Timeout" if status == "timeout" else "ExecutionError"} if status != "ok" else {})},
        [], res)
    spans = [root]
    for i, st in enumerate(steps):
        parent = root_id if st.parent is None else sids[st.parent + 1]
        a = st.attributes
        attrs: dict[str, Any] = {"agentlens.span.kind": st.kind, "agentlens.workflow_id": f"{experiment_id}:{case_id}"}
        for k, v in a.items():
            attrs[ATTR_MAP.get(k, k)] = v
        if st.kind == "llm":
            attrs.setdefault("gen_ai.request.model", model or "mock-model")
        if st.status == "error":
            attrs.setdefault("error.type", "ToolError")
        events = []
        if st.status == "error" and st.error:
            events.append({"name": "exception", "time": None, "attributes": {"exception.message": st.error}})
        start = started + timedelta(milliseconds=st.start_offset_ms)
        spans.append(NormSpan(tid, sids[i + 1], parent, st.name, start, start + timedelta(milliseconds=st.duration_ms),
                              st.status, st.error, attrs, events, res))
    return spans


def utcnow() -> datetime:
    return datetime.now(UTC)
