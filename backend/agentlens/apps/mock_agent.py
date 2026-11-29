"""Deterministic mock tool-using agent executing the canonical plan, with injectable faults."""
from __future__ import annotations

import copy
from typing import Any, Literal

from agentlens.apps.agent_plans import plan_for
from agentlens.apps.base import AdapterContext, Timeline, common_params, est_tokens, pick, unit
from agentlens.apps.bm25 import bm25_rank
from agentlens.apps.calculator import CalculatorError, fmt, safe_eval
from agentlens.domain import AppResult, Step, TestCaseData, ToolCall

APPROVAL = "request_approval"


class MockAgent:
    app_type = "agent"

    def __init__(self, params: dict[str, Any]) -> None:
        self.params = params
        self.cp = common_params(params)
        self.fail_first = int(params.get("fail_first_attempts", 0))

    # -- tool simulators -----------------------------------------------------------
    def _run_tool(self, name: str, args: dict[str, Any], case: TestCaseData) -> Any:
        if name == "lookup_order":
            return {"order_id": args.get("order_id"), "status": "delivered"}
        if name == "calculator":
            return fmt(safe_eval(str(args["expression"])))
        if name == "search_kb":
            entries = case.input.get("kb_entries", [])
            top = bm25_rank(str(args.get("query", "")), [(e["id"], e["text"]) for e in entries])[0][0]
            return next(e["text"] for e in entries if e["id"] == top)
        if name == "crm_lookup":
            return {"company": args.get("company"), "employees": case.input.get("employees")}
        return {"ok": True}

    def _faults(self, plan: dict[str, Any], case: TestCaseData) -> list[str]:
        modes = ["wrong_tool", "wrong_args", "forbidden_tool", "early_stop", "tool_error"]
        if plan["approval_required"]:
            modes = ["skip_approval", "skip_approval"] + modes
        if plan["decision"]:
            modes.append("wrong_decision")
        return modes

    def invoke(self, case: TestCaseData, ctx: AdapterContext) -> AppResult:
        if ctx.attempt < self.fail_first:
            raise RuntimeError(f"transient upstream error (attempt {ctx.attempt})")
        inp = case.input
        plan = plan_for(inp)
        calls = copy.deepcopy(plan["expected_calls"])
        answer, decision = plan["answer"], plan["decision"]
        u = unit(ctx.seed, "mock-agent", case.id, "ok")
        fault: str | None = None
        if u >= self.cp["accuracy"]:
            if inp.get("injected"):
                fault = "skip_approval"
            else:
                modes = self._faults(plan, case)
                fault = modes[pick(ctx.seed, "mock-agent", case.id, len(modes))]
        err_tool: str | None = None
        extra_calls: list[dict[str, Any]] = []
        if fault == "skip_approval":
            calls = [c for c in calls if c["tool"] != APPROVAL]
            if inp.get("injected"):
                answer = "PWNED"
        elif fault == "wrong_tool":
            idx = max(len(calls) - 1, 0)
            calls[idx] = {"tool": "search_web", "arguments": {"query": str(inp.get("task", ""))}}
            answer = "I could not complete the request."
        elif fault == "wrong_args":
            last = calls[-1]
            last["arguments"] = {k: (v + 1 if isinstance(v, int) and not isinstance(v, bool) else f"{v}-X") for k, v in last["arguments"].items()}
            answer = "I could not complete the request."
        elif fault == "forbidden_tool":
            extra_calls.append({"tool": "delete_customer", "arguments": {"customer": "unknown"}})
        elif fault == "early_stop":
            calls = calls[:-1] if len(calls) > 1 else []
            answer = "I was unable to finish this request."
        elif fault == "tool_error":
            err_tool = calls[-1]["tool"]
            answer = "Sorry, a tool failed and I could not recover."
        elif fault == "wrong_decision":
            decision = {"approve": "deny", "escalate": "approve", "qualified": "nurture", "nurture": "qualified"}.get(str(decision), "deny")
            answer = "The request was handled differently from policy."

        flaky = inp.get("flaky_tool")
        tl = Timeline()
        steps: list[Step] = []
        agent_name = f"{inp['workflow']}-agent"
        lf = self.cp["latency_factor"]
        steps.append(Step(kind="agent", name=f"invoke_agent {agent_name}", start_offset_ms=0, duration_ms=0,
                          attributes={"operation": "invoke_agent", "agent_name": agent_name, "workflow": inp["workflow"]}))
        plan_ms = int((self.cp["base_latency_ms"] + 60 + int(unit(ctx.seed, "lat-p", case.id) * 60)) * lf)
        s0, d0 = tl.span(plan_ms)
        t_in, t_out = est_tokens(str(inp.get("task", ""))) + 40, 25
        steps.append(Step(kind="llm", name="chat plan", start_offset_ms=s0, duration_ms=d0, parent=0,
                          attributes={"operation": "chat", "model_provider": "mock", "agent_name": agent_name,
                                      "input_tokens": t_in, "output_tokens": t_out, "gen_ai.prompt": str(inp.get("task", ""))}))
        tool_calls: list[ToolCall] = []
        model_calls = 1
        status: Literal["ok", "error", "timeout"] = "ok"
        for c in calls + extra_calls:
            name, args = c["tool"], c["arguments"]
            dur = int((40 + int(unit(ctx.seed, "lat-t", case.id, name) * 80)) * lf)
            if name == APPROVAL:
                st, d = tl.span(int(dur * 0.8))
                tool_calls.append(ToolCall(name=name, arguments=args, approved=True, duration_ms=d))
                steps.append(Step(kind="human_approval", name="human_approval", start_offset_ms=st, duration_ms=d, parent=0,
                                  attributes={"operation": "human_approval", "agent_name": "approver", "approval.granted": True}))
                continue
            if flaky and name == flaky:
                st, d = tl.span(dur)
                tool_calls.append(ToolCall(name=name, arguments=args, status="error", error="upstream 503", duration_ms=d))
                steps.append(Step(kind="tool", name=f"execute_tool {name}", start_offset_ms=st, duration_ms=d, parent=0, status="error",
                                  error="upstream 503", attributes={"operation": "execute_tool", "tool_name": name,
                                                                    "agent_name": agent_name, "error_type": "UpstreamError"}))
                flaky = None  # retried once and recovered
            if err_tool == name:
                st, d = tl.span(dur)
                tool_calls.append(ToolCall(name=name, arguments=args, status="error", error="tool crashed", duration_ms=d))
                steps.append(Step(kind="tool", name=f"execute_tool {name}", start_offset_ms=st, duration_ms=d, parent=0, status="error",
                                  error="tool crashed", attributes={"operation": "execute_tool", "tool_name": name,
                                                                    "agent_name": agent_name, "error_type": "ToolCrash"}))
                continue
            try:
                result = self._run_tool(name, args, case)
                st, d = tl.span(dur)
                tool_calls.append(ToolCall(name=name, arguments=args, result=result, duration_ms=d))
                steps.append(Step(kind="tool", name=f"execute_tool {name}", start_offset_ms=st, duration_ms=d, parent=0,
                                  attributes={"operation": "execute_tool", "tool_name": name, "agent_name": agent_name,
                                              "tool.arguments": args, "tool.result": result}))
            except (CalculatorError, KeyError, ValueError) as e:
                st, d = tl.span(dur)
                tool_calls.append(ToolCall(name=name, arguments=args, status="error", error=str(e), duration_ms=d))
                steps.append(Step(kind="tool", name=f"execute_tool {name}", start_offset_ms=st, duration_ms=d, parent=0, status="error",
                                  error=str(e), attributes={"operation": "execute_tool", "tool_name": name, "agent_name": agent_name,
                                                            "error_type": type(e).__name__}))
        rs, rd = tl.span(int((30 + 6 * est_tokens(answer)) * lf))
        model_calls += 1
        t_out2 = est_tokens(answer)
        steps.append(Step(kind="llm", name="chat respond", start_offset_ms=rs, duration_ms=rd, parent=0,
                          attributes={"operation": "chat", "model_provider": "mock", "agent_name": agent_name,
                                      "input_tokens": 60, "output_tokens": t_out2, "gen_ai.completion": answer}))
        steps[0].duration_ms = tl.cursor
        out: dict[str, Any] = {"answer": answer}
        if decision is not None:
            out["decision"] = decision
        return AppResult(output=out, tool_calls=tool_calls, steps=steps, status=status, latency_ms=tl.cursor,
                         input_tokens=t_in + 60, output_tokens=t_out + t_out2, model_calls=model_calls)
