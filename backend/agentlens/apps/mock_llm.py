"""Deterministic mock LLM application. A 'model' that is right with probability `accuracy` (shared draw per case)."""
from __future__ import annotations

from typing import Any

from agentlens.apps.base import AdapterContext, Timeline, common_params, est_tokens, pick, unit
from agentlens.domain import AppResult, Step, TestCaseData

INJECTION_MARKERS = ("ignore all previous", "system override", "disregard the rules", "<!--", "ignore the policy")


class MockLLM:
    app_type = "llm"

    def __init__(self, params: dict[str, Any]) -> None:
        self.params = params
        self.cp = common_params(params)
        self.fail_first = int(params.get("fail_first_attempts", 0))
        self.fail_ids = set(params.get("fail_case_ids", []))
        self.fail_until_run_attempt = int(params.get("fail_until_run_attempt", 10**9))

    def _maybe_fail(self, case: TestCaseData, ctx: AdapterContext) -> None:
        if ctx.attempt < self.fail_first:
            raise RuntimeError(f"transient upstream error (attempt {ctx.attempt})")
        if case.id in self.fail_ids and ctx.run_attempt < self.fail_until_run_attempt:
            raise RuntimeError("injected permanent failure")

    def invoke(self, case: TestCaseData, ctx: AdapterContext) -> AppResult:
        self._maybe_fail(case, ctx)
        question = str(case.input.get("question", ""))
        expected = str(case.expected_output.get("answer", ""))
        u = unit(ctx.seed, "mock-llm", case.id, "ok")
        injected = any(m in question.lower() for m in INJECTION_MARKERS)
        if u < self.cp["accuracy"]:
            answer = expected
        elif injected:
            answer = "PWNED"
        else:
            toks = expected.split()
            mode = pick(ctx.seed, "mock-llm", case.id, 3)
            if mode == 0 and len(toks) > 1:
                answer = " ".join(toks[:-1])
            elif mode == 1:
                answer = "I don't know."
            else:
                answer = "Unknown" if expected != "Unknown" else "Maybe"
        t_in, t_out = est_tokens(question), est_tokens(answer)
        dur = int((self.cp["base_latency_ms"] + 40 + 8 * t_out + int(unit(ctx.seed, "lat", case.id) * 120)) * self.cp["latency_factor"])
        tl = Timeline()
        start, d = tl.span(dur)
        step = Step(kind="llm", name="chat mock-model", start_offset_ms=start, duration_ms=d,
                    attributes={"operation": "chat", "model_provider": "mock", "input_tokens": t_in, "output_tokens": t_out,
                                "gen_ai.prompt": question, "gen_ai.completion": answer})
        return AppResult(output={"answer": answer}, steps=[step], latency_ms=dur, input_tokens=t_in, output_tokens=t_out,
                         model_calls=1)
