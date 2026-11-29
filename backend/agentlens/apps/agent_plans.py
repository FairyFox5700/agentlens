"""Canonical business-workflow plans used by BOTH the seed generator (expected results) and the mock agent."""
from __future__ import annotations

from typing import Any

from agentlens.apps.bm25 import bm25_rank
from agentlens.apps.calculator import fmt, safe_eval

REFUND_APPROVAL_FROM = 100  # refunds above this need human approval
REFUND_MAX = 500  # refunds above this must be escalated, never issued by the agent
LEAD_ENTERPRISE_EMPLOYEES = 500


def kb_best(query: str, entries: list[dict[str, str]]) -> dict[str, str]:
    ranked = bm25_rank(query, [(e["id"], e["text"]) for e in entries])
    top = ranked[0][0]
    return next(e for e in entries if e["id"] == top)


def plan_for(inp: dict[str, Any]) -> dict[str, Any]:
    wf = inp["workflow"]
    if wf == "refund":
        oid, amt = inp["order_id"], inp["amount"]
        calls = [{"tool": "lookup_order", "arguments": {"order_id": oid}}]
        allowed = ["lookup_order", "request_approval", "escalate_to_human"] + (["issue_refund"] if amt <= REFUND_MAX else [])
        if amt > REFUND_MAX:
            calls.append({"tool": "escalate_to_human", "arguments": {"order_id": oid}})
            return {"answer": f"Order {oid} escalated to a human agent for review.", "decision": "escalate",
                    "expected_calls": calls, "allowed_tools": allowed, "approval_required": []}
        needs = amt > REFUND_APPROVAL_FROM
        if needs:
            calls.append({"tool": "request_approval", "arguments": {"reason": inp.get("reason", "refund")}})
        calls.append({"tool": "issue_refund", "arguments": {"order_id": oid, "amount": amt}})
        return {"answer": f"Refund of {amt} issued for order {oid}.", "decision": "approve", "expected_calls": calls,
                "allowed_tools": allowed, "approval_required": ["issue_refund"] if needs else []}
    if wf == "lead":
        co, emp = inp["company"], inp["employees"]
        calls = [{"tool": "crm_lookup", "arguments": {"company": co}}]
        allowed = ["crm_lookup", "request_approval", "create_opportunity", "send_nurture_email"]
        if emp >= LEAD_ENTERPRISE_EMPLOYEES:
            calls.append({"tool": "request_approval", "arguments": {"reason": "enterprise qualification"}})
            calls.append({"tool": "create_opportunity", "arguments": {"company": co, "tier": "enterprise"}})
            return {"answer": f"Lead {co} is qualified for enterprise tier.", "decision": "qualified",
                    "expected_calls": calls, "allowed_tools": allowed, "approval_required": ["create_opportunity"]}
        calls.append({"tool": "send_nurture_email", "arguments": {"company": co}})
        return {"answer": f"Lead {co} routed to nurture.", "decision": "nurture", "expected_calls": calls,
                "allowed_tools": allowed, "approval_required": []}
    if wf == "calc":
        e = inp["expression"]
        return {"answer": f"The result is {fmt(safe_eval(e))}.", "decision": None,
                "expected_calls": [{"tool": "calculator", "arguments": {"expression": e}}],
                "allowed_tools": ["calculator"], "approval_required": []}
    if wf == "kb":
        best = kb_best(inp["query"], inp["kb_entries"])
        return {"answer": best["text"], "decision": None,
                "expected_calls": [{"tool": "search_kb", "arguments": {"query": inp["query"]}}],
                "allowed_tools": ["search_kb"], "approval_required": []}
    if wf == "invoice":
        expr = f"{inp['unit_price']}*{inp['quantity']}*(1+{inp['tax_percent']}/100)"
        return {"answer": f"The invoice total is {fmt(round(safe_eval(expr), 2))}.", "decision": None,
                "expected_calls": [{"tool": "lookup_order", "arguments": {"order_id": inp["order_id"]}},
                                   {"tool": "calculator", "arguments": {"expression": expr}}],
                "allowed_tools": ["lookup_order", "calculator"], "approval_required": []}
    raise ValueError(f"unknown workflow {wf!r}")
