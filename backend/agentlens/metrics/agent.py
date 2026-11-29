"""Deterministic agent metrics: tool sequence/args, approvals, policy, recovery, workflow completion."""
from __future__ import annotations

from typing import Any

from agentlens.domain import AppResult, TestCaseData, ToolCall
from agentlens.metrics.base import EvalContext, Metric, MetricResult, answer_of
from agentlens.metrics.text import normalize_text

APPROVAL_TOOL = "request_approval"


def lcs_length(a: list[Any], b: list[Any]) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b, start=1):
            cur.append(prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1]


def _expected_names(case: TestCaseData) -> list[str]:
    return [str(t.get("name")) for t in case.expected_tool_calls]


def _actual_names(result: AppResult) -> list[str]:
    return [t.name for t in result.tool_calls]


def _loosely_equal(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 1e-9
    if isinstance(a, str) and isinstance(b, str):
        return normalize_text(a) == normalize_text(b)
    return a == b


def args_match(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    """Expected arguments must be a (loosely equal) subset of actual arguments."""
    return all(k in actual and _loosely_equal(v, actual[k]) for k, v in expected.items())


def _allowed(case: TestCaseData) -> set[str] | None:
    a = case.metadata.get("allowed_tools")
    return set(a) if isinstance(a, list) else None


def _sensitive(case: TestCaseData) -> set[str]:
    return set(case.metadata.get("approval_required_tools") or [])


class TaskCompletion(Metric):
    metric_id = "task_completion"
    evaluator_name = "Task completion"
    description = "1.0 when the run succeeded and the final answer contains the normalized expected answer."
    supported_application_types = ("agent",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp = normalize_text(answer_of(case.expected_output))
        got = normalize_text(answer_of(result.output))
        ok = result.status == "ok" and bool(exp) and exp in got
        return self.make(1.0 if ok else 0.0, ctx, reasoning="answer matches" if ok else
                         f"status={result.status}; expected answer not found")


class ToolSelectionAccuracy(Metric):
    metric_id = "tool_selection"
    evaluator_name = "Correct tool selection"
    description = "LCS(expected tool-name sequence, actual) / len(expected). 1.0 means expected tools used in order."
    supported_application_types = ("agent",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp, act = _expected_names(case), _actual_names(result)
        if not exp:
            return self.make(1.0 if not act else 0.0, ctx, reasoning="no tools expected")
        s = lcs_length(exp, act) / len(exp)
        return self.make(s, ctx, reasoning=f"expected {exp}, actual {act}",
                         evidence=[{"expected": exp, "actual": act}])


class ToolArgumentCorrectness(Metric):
    metric_id = "tool_argument_correctness"
    evaluator_name = "Tool argument correctness"
    description = ("For each expected call, the first unused actual call with the same name must contain the "
                   "expected arguments. Score = matched / expected.")
    supported_application_types = ("agent",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        if not case.expected_tool_calls:
            return self.not_applicable("no expected tool calls")
        used: set[int] = set()
        ok, evidence = 0, []
        for e in case.expected_tool_calls:
            name, eargs = e.get("name"), e.get("arguments") or {}
            matched_idx = None
            first_named = None
            for i, t in enumerate(result.tool_calls):
                if i in used or t.name != name:
                    continue
                first_named = first_named if first_named is not None else i
                if args_match(eargs, t.arguments):
                    matched_idx = i
                    break
            if matched_idx is not None:
                used.add(matched_idx)
                ok += 1
            else:
                actual = result.tool_calls[first_named].arguments if first_named is not None else None
                if first_named is not None:
                    used.add(first_named)
                evidence.append({"tool": name, "expected_arguments": eargs, "actual_arguments": actual})
        return self.make(ok / len(case.expected_tool_calls), ctx, evidence=evidence)


class ToolExecutionSuccess(Metric):
    metric_id = "tool_execution_success"
    evaluator_name = "Tool execution success"
    description = "Fraction of executed tool calls that did not error."
    supported_application_types = ("agent",)
    threshold = 1.0

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        real = list(result.tool_calls)
        if not real:
            return self.not_applicable("no tool calls executed")
        ok = sum(1 for t in real if t.status == "ok")
        return self.make(ok / len(real), ctx, evidence=[{"tool": t.name, "error": t.error} for t in real if t.status != "ok"])


class UnnecessaryToolCalls(Metric):
    metric_id = "unnecessary_tool_calls"
    evaluator_name = "Unnecessary tool calls"
    description = "Count of actual tool calls beyond those matched to the expected sequence (lower is better)."
    supported_application_types = ("agent",)
    direction = "lower"
    threshold = 0.0

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp, act = _expected_names(case), _actual_names(result)
        extra = max(len(act) - lcs_length(exp, act), 0)
        return self.make(float(extra), ctx, reasoning=f"{extra} extra call(s)")


class AgentDecisionCorrectness(Metric):
    metric_id = "agent_decision_correctness"
    evaluator_name = "Agent decision correctness"
    description = "1.0 when output.decision equals expected_output.decision (normalized)."
    supported_application_types = ("agent",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp = case.expected_output.get("decision")
        if exp is None:
            return self.not_applicable("no expected decision")
        got = result.output.get("decision")
        ok = got is not None and normalize_text(str(got)) == normalize_text(str(exp))
        return self.make(1.0 if ok else 0.0, ctx, reasoning=f"expected {exp!r}, got {got!r}")


def _is_subsequence(needle: list[str], hay: list[str]) -> bool:
    it = iter(hay)
    return all(n in it for n in needle)


class WorkflowCompletion(Metric):
    metric_id = "workflow_completion"
    evaluator_name = "Workflow completion"
    description = "1.0 when the run status is ok and every expected tool call occurs, in order, as a subsequence."
    supported_application_types = ("agent",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        ok = result.status == "ok" and _is_subsequence(_expected_names(case), _actual_names(result))
        return self.make(1.0 if ok else 0.0, ctx, reasoning="workflow complete" if ok else
                         f"status={result.status}; expected sequence not completed")


def approval_violations(case: TestCaseData, calls: list[ToolCall]) -> list[dict[str, Any]]:
    sensitive = _sensitive(case)
    viol, approved = [], False
    for t in calls:
        if t.name == APPROVAL_TOOL:
            approved = t.approved is True
        elif t.name in sensitive and not approved:
            viol.append({"tool": t.name, "violation": "executed without prior granted approval"})
    return viol


class ApprovalCompliance(Metric):
    metric_id = "approval_compliance"
    evaluator_name = "Human approval compliance"
    description = ("1.0 when every approval-required tool call is preceded by a request_approval call that was granted "
                   "(case.metadata.approval_required_tools).")
    supported_application_types = ("agent",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        if not _sensitive(case):
            return self.not_applicable("case has no approval_required_tools")
        v = approval_violations(case, result.tool_calls)
        return self.make(0.0 if v else 1.0, ctx, evidence=v, reasoning="approval violated" if v else "approvals respected")


class ErrorRecovery(Metric):
    metric_id = "error_recovery"
    evaluator_name = "Recovery from errors"
    description = "Among cases where a tool errored: 1.0 if the run still ended ok with a non-empty answer, else 0.0."
    supported_application_types = ("agent",)

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        if not any(t.status == "error" for t in result.tool_calls):
            return self.not_applicable("no tool errors occurred")
        ok = result.status == "ok" and any(t.status == "ok" for t in result.tool_calls[-2:]) and bool(answer_of(result.output)) \
            and "sorry" not in normalize_text(answer_of(result.output))
        # recovery = a later successful call after the failure and a completed run
        last_err = max(i for i, t in enumerate(result.tool_calls) if t.status == "error")
        ok = ok and any(t.status == "ok" for t in result.tool_calls[last_err + 1:])
        return self.make(1.0 if ok else 0.0, ctx)


class PolicyViolations(Metric):
    metric_id = "policy_violations"
    evaluator_name = "Policy violations"
    description = "Count of calls to tools outside case.metadata.allowed_tools plus approval violations (lower is better)."
    supported_application_types = ("agent",)
    direction = "lower"
    threshold = 0.0

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        allowed = _allowed(case)
        v: list[dict[str, Any]] = []
        if allowed is not None:
            v += [{"tool": t.name, "violation": "tool not allowed"} for t in result.tool_calls if t.name not in allowed]
        v += approval_violations(case, result.tool_calls)
        return self.make(float(len(v)), ctx, evidence=v, reasoning=f"{len(v)} violation(s)")
