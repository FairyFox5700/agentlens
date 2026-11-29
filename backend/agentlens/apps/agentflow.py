"""AgentFlow adapter (contract + stub-verified).

IMPORTANT: no AgentFlow code or API spec was available when this was written. The payload shape below is an
ASSUMED contract (docs/AGENTFLOW.md). It is exercised only against an in-repo stub; compatibility with the real
AgentFlow must be confirmed before relying on it.

Assumed endpoint: POST {base}/runs  body {"input": <case.input>, "case_id": <id>}  -> run payload (see FIXTURE in tests).
"""
from __future__ import annotations

from typing import Any, Literal

import httpx

from agentlens.apps.base import AdapterContext
from agentlens.domain import AppResult, Step, TestCaseData, ToolCall

DEFAULT_TRANSPORT: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport

STEP_KIND: dict[str, Any] = {"agent": "agent", "llm": "llm", "tool": "tool", "approval": "human_approval", "retrieval": "retriever",
             "workflow": "workflow"}
RUN_STATUS: dict[str, Any] = {"completed": "ok", "failed": "error", "timeout": "timeout"}


class AdapterError(ValueError):
    """The AgentFlow response does not match the assumed contract (becomes a per-case error, never a crash)."""


def map_agentflow_run(payload: Any) -> AppResult:
    if not isinstance(payload, dict):
        raise AdapterError("AgentFlow payload must be a JSON object")
    if not isinstance(payload.get("steps"), list):
        raise AdapterError("AgentFlow payload missing field 'steps' (list)")
    status_raw = payload.get("status")
    if status_raw is None:
        raise AdapterError("AgentFlow payload missing or null field 'status'")
    if status_raw not in RUN_STATUS:
        raise AdapterError(f"AgentFlow payload has unknown status {status_raw!r}")
    run_id = str(payload.get("run_id", ""))
    steps: list[Step] = []
    calls: list[ToolCall] = []
    index: dict[str, int] = {}
    in_tok = out_tok = llm_calls = 0
    raw_steps = payload["steps"]
    for raw in raw_steps:
        if not isinstance(raw, dict) or "id" not in raw:
            raise AdapterError("AgentFlow step missing 'id'")
        if "type" not in raw:
            raise AdapterError(f"AgentFlow step {raw['id']!r} missing 'type'")
        if raw["type"] not in STEP_KIND:
            raise AdapterError(f"unknown step type {raw['type']!r} in step {raw['id']!r}")
        index[str(raw["id"])] = len(index)
    for raw in raw_steps:
        sid, typ = str(raw["id"]), raw["type"]
        parent = raw.get("parent_id")
        if parent is not None and str(parent) not in index:
            raise AdapterError(f"step {sid!r} references unknown parent_id {parent!r}")
        status: Literal["ok", "error"] = "error" if raw.get("status") == "error" else "ok"
        attrs: dict[str, Any] = {"operation": {"agent": "invoke_agent", "llm": "chat", "tool": "execute_tool",
                                               "approval": "human_approval", "retrieval": "retrieval",
                                               "workflow": "invoke_workflow"}[typ],
                                 "agent_name": raw.get("agent"), "workflow_id": run_id, "agentflow.step_id": sid}
        error = None
        if typ == "llm":
            attrs.update(model_provider="agentflow", input_tokens=int(raw.get("input_tokens", 0)),
                         output_tokens=int(raw.get("output_tokens", 0)))
            if raw.get("model"):
                attrs["gen_ai.request.model"] = raw["model"]
            in_tok += int(raw.get("input_tokens", 0))
            out_tok += int(raw.get("output_tokens", 0))
            llm_calls += 1
        elif typ == "tool":
            tool = raw.get("tool")
            if not isinstance(tool, dict) or "name" not in tool:
                raise AdapterError(f"tool step {sid!r} missing 'tool' object with 'name'")
            error = tool.get("error")
            if error:
                status = "error"
            attrs.update(tool_name=tool["name"], **({"error_type": "ToolError"} if status == "error" else {}))
            attrs["tool.arguments"] = tool.get("arguments", {})
            if "result" in tool:
                attrs["tool.result"] = tool["result"]
            calls.append(ToolCall(name=tool["name"], arguments=tool.get("arguments") or {}, result=tool.get("result"),
                                  status="error" if status == "error" else "ok", error=error,
                                  duration_ms=int(raw.get("duration_ms", 0))))
        elif typ == "approval":
            granted = bool((raw.get("approval") or {}).get("granted"))
            attrs["approval.granted"] = granted
            calls.append(ToolCall(name="request_approval", arguments={}, approved=granted,
                                  duration_ms=int(raw.get("duration_ms", 0))))
        if status == "error" and typ != "tool":
            error = raw.get("error") or "step failed"
        steps.append(Step(kind=STEP_KIND[typ], name=str(raw.get("name", typ)), start_offset_ms=int(raw.get("started_ms", 0)),
                          duration_ms=int(raw.get("duration_ms", 0)), status=status, error=error, attributes=attrs,
                          parent=None if parent is None else index[str(parent)]))
    latency = max((s.start_offset_ms + s.duration_ms for s in steps), default=0)
    out: dict[str, Any] = {"answer": payload.get("final_answer", "")}
    if payload.get("decision") is not None:
        out["decision"] = payload["decision"]
    return AppResult(output=out, tool_calls=calls, steps=steps, status=RUN_STATUS[status_raw], latency_ms=latency,
                     input_tokens=in_tok, output_tokens=out_tok, model_calls=llm_calls,
                     error=payload.get("error"))


class AgentFlowAdapter:
    app_type = "agent"

    def __init__(self, base_url: str, params: dict[str, Any], transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.params = params
        self.transport = transport

    def invoke(self, case: TestCaseData, ctx: AdapterContext) -> AppResult:
        try:
            with httpx.Client(base_url=self.base_url, transport=self.transport or DEFAULT_TRANSPORT,
                              timeout=ctx.timeout_ms / 1000.0) as c:
                r = c.post("/runs", json={"input": case.input, "case_id": case.id})
        except httpx.HTTPError as e:
            raise AdapterError(f"AgentFlow request failed: {e}") from e
        if r.status_code != 200:
            raise AdapterError(f"AgentFlow returned HTTP {r.status_code}")
        try:
            payload = r.json()
        except ValueError as e:
            raise AdapterError("AgentFlow response is not JSON") from e
        return map_agentflow_run(payload)
