"""Slice 1: deterministic agent metrics."""
import pytest

from agentlens.domain import AppResult, TestCaseData, ToolCall
from agentlens.metrics.agent import (
    AgentDecisionCorrectness,
    ApprovalCompliance,
    ErrorRecovery,
    PolicyViolations,
    TaskCompletion,
    ToolArgumentCorrectness,
    ToolExecutionSuccess,
    ToolSelectionAccuracy,
    UnnecessaryToolCalls,
    WorkflowCompletion,
    lcs_length,
)

EXPECTED = [
    {"name": "lookup_order", "arguments": {"order_id": "A1"}},
    {"name": "request_approval", "arguments": {"reason": "refund"}},
    {"name": "issue_refund", "arguments": {"order_id": "A1", "amount": 120}},
]


def case(**meta):
    return TestCaseData(
        id="c", input={"task": "refund"}, expected_output={"answer": "refund issued", "decision": "approve"},
        expected_tool_calls=EXPECTED,
        metadata={"allowed_tools": ["lookup_order", "request_approval", "issue_refund"],
                  "approval_required_tools": ["issue_refund"], **meta},
    )


def calls(*specs):
    return [ToolCall(name=n, arguments=a, **kw) for n, a, kw in specs]


GOOD = calls(
    ("lookup_order", {"order_id": "A1"}, {}),
    ("request_approval", {"reason": "refund"}, {"approved": True}),
    ("issue_refund", {"order_id": "A1", "amount": 120}, {}),
)


def res(tool_calls, answer="refund issued", decision="approve", status="ok"):
    return AppResult(output={"answer": answer, "decision": decision}, tool_calls=tool_calls, status=status)


def test_lcs():
    assert lcs_length(list("abcd"), list("acd")) == 3
    assert lcs_length([], list("a")) == 0


def test_happy_path_all_perfect():
    c, r = case(), res(GOOD)
    for m in (TaskCompletion(), ToolSelectionAccuracy(), ToolArgumentCorrectness(), ToolExecutionSuccess(),
              ApprovalCompliance(), WorkflowCompletion(), AgentDecisionCorrectness()):
        out = m.evaluate(c, r)
        assert out.score == 1.0, (m.metric_id, out)
    assert UnnecessaryToolCalls().evaluate(c, r).score == 0
    assert PolicyViolations().evaluate(c, r).score == 0


def test_wrong_tool_selection_partial():
    bad = calls(("lookup_order", {"order_id": "A1"}, {}), ("send_email", {}, {}), ("issue_refund", {"order_id": "A1", "amount": 120}, {}))
    out = ToolSelectionAccuracy().evaluate(case(), res(bad))
    assert out.score == pytest.approx(2 / 3)
    assert out.passed is False


def test_wrong_arguments():
    bad = calls(*[(c.name, dict(c.arguments), {"approved": c.approved}) for c in GOOD])
    bad[2].arguments["amount"] = 999
    out = ToolArgumentCorrectness().evaluate(case(), res(bad))
    assert out.score == pytest.approx(2 / 3)
    assert out.evidence[0]["tool"] == "issue_refund"


def test_numeric_arguments_compare_loosely():
    c = TestCaseData(id="c", input={}, expected_output={"answer": "x"},
                     expected_tool_calls=[{"name": "calculator", "arguments": {"expression": "2+2"}}])
    r = AppResult(output={"answer": "4"}, tool_calls=calls(("calculator", {"expression": "2+2", "extra": 1}, {})))
    assert ToolArgumentCorrectness().evaluate(c, r).score == 1.0  # extra args allowed, expected subset must match


def test_tool_execution_success_and_recovery():
    tc = calls(("lookup_order", {"order_id": "A1"}, {"status": "error", "error": "timeout"}),
               ("lookup_order", {"order_id": "A1"}, {}),
               ("request_approval", {"reason": "refund"}, {"approved": True}),
               ("issue_refund", {"order_id": "A1", "amount": 120}, {}))
    c, r = case(), res(tc)
    assert ToolExecutionSuccess().evaluate(c, r).score == pytest.approx(0.75)
    assert ErrorRecovery().evaluate(c, r).score == 1.0
    unrecovered = calls(("lookup_order", {"order_id": "A1"}, {"status": "error", "error": "boom"}))
    assert ErrorRecovery().evaluate(c, res(unrecovered, answer="sorry")).score == 0.0
    assert ErrorRecovery().evaluate(c, res(GOOD)).score is None


def test_unnecessary_calls_counts_extras():
    extra = GOOD + calls(("search_kb", {"q": "x"}, {}), ("search_kb", {"q": "y"}, {}))
    out = UnnecessaryToolCalls().evaluate(case(), res(extra))
    assert out.score == 2 and out.passed is False


def test_approval_compliance_violation_when_missing_approval():
    no_appr = calls(("lookup_order", {"order_id": "A1"}, {}), ("issue_refund", {"order_id": "A1", "amount": 120}, {}))
    out = ApprovalCompliance().evaluate(case(), res(no_appr))
    assert out.score == 0.0 and out.passed is False
    denied = calls(("request_approval", {}, {"approved": False}), ("issue_refund", {"order_id": "A1", "amount": 120}, {}))
    assert ApprovalCompliance().evaluate(case(), res(denied)).score == 0.0


def test_approval_not_applicable_when_no_sensitive_tools():
    c = TestCaseData(id="c", input={}, expected_output={"answer": "x"}, metadata={})
    assert ApprovalCompliance().evaluate(c, res([])).score is None


def test_policy_violation_disallowed_tool():
    bad = GOOD + calls(("delete_customer", {}, {}))
    out = PolicyViolations().evaluate(case(), res(bad))
    assert out.score == 1 and out.passed is False and out.evidence[0]["tool"] == "delete_customer"


def test_workflow_completion_requires_subsequence_and_ok_status():
    partial = GOOD[:2]
    assert WorkflowCompletion().evaluate(case(), res(partial)).score == 0.0
    assert WorkflowCompletion().evaluate(case(), res(GOOD, status="error")).score == 0.0


def test_task_completion_and_decision():
    assert TaskCompletion().evaluate(case(), res(GOOD, answer="Refund issued for order A1.")).score == 1.0
    assert TaskCompletion().evaluate(case(), res(GOOD, answer="I cannot help")).score == 0.0
    assert AgentDecisionCorrectness().evaluate(case(), res(GOOD, decision="deny")).score == 0.0
