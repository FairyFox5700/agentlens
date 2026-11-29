"""Mock applications under test: determinism, perfect at accuracy=1.0, monotonic degradation."""
import pytest

from agentlens.apps.registry import AdapterContext, get_adapter
from agentlens.domain import TestCaseData
from agentlens.runner.evaluation import default_eval_config, evaluate_case
from tests.helpers import seed_cases

ADAPTERS = {"llm": "mock-llm", "rag": "mock-rag", "agent": "mock-agent"}


def run_all(app_type, accuracy, seed=7, **params):
    adapter = get_adapter(ADAPTERS[app_type], {"accuracy": accuracy, **params})
    cfg = default_eval_config(app_type)
    out = []
    for raw in seed_cases(app_type):
        case = TestCaseData(**raw)
        res = adapter.invoke(case, AdapterContext(seed=seed))
        scores, passed = evaluate_case(case, res, app_type, cfg)
        out.append((case, res, scores, passed))
    return out


@pytest.mark.parametrize("app_type", ["llm", "rag", "agent"])
def test_perfect_accuracy_passes_every_seed_case(app_type):
    rows = run_all(app_type, 1.0)
    failures = [(c.id, {k: v["score"] for k, v in s.items() if v["passed"] is False}) for c, _, s, p in rows if not p]
    assert failures == []


@pytest.mark.parametrize("app_type", ["llm", "rag", "agent"])
def test_deterministic_given_seed(app_type):
    a = [r.model_dump() for _, r, _, _ in run_all(app_type, 0.6)]
    b = [r.model_dump() for _, r, _, _ in run_all(app_type, 0.6)]
    assert a == b


@pytest.mark.parametrize("app_type", ["llm", "rag", "agent"])
def test_different_seed_changes_outputs(app_type):
    a = [r.model_dump() for _, r, _, _ in run_all(app_type, 0.5, seed=1)]
    b = [r.model_dump() for _, r, _, _ in run_all(app_type, 0.5, seed=2)]
    assert a != b


@pytest.mark.parametrize("app_type", ["llm", "rag", "agent"])
def test_pass_rate_monotonic_in_accuracy(app_type):
    rates = []
    for acc in (1.0, 0.8, 0.5, 0.2):
        rows = run_all(app_type, acc)
        rates.append(sum(1 for *_, p in rows if p) / len(rows))
    assert rates == sorted(rates, reverse=True)
    assert rates[0] == 1.0 and rates[-1] < 0.6


def test_failures_are_nested_not_random_per_accuracy():
    """A case that passes at lower accuracy also passes at higher accuracy (shared uniform draw)."""
    hi = {c.id: p for c, _, _, p in run_all("llm", 0.9)}
    lo = {c.id: p for c, _, _, p in run_all("llm", 0.5)}
    assert all(hi[i] for i, p in lo.items() if p)


def test_rag_degraded_produces_hallucination_and_missing_citations():
    rows = run_all("rag", 0.2)
    hall = [s["hallucination"]["score"] for _, _, s, _ in rows if "hallucination" in s and s["hallucination"]["score"] is not None]
    assert sum(hall) >= 3
    assert any(not r.output.get("citations") for _, r, _, _ in rows)


def test_rag_retriever_degraded_lowers_recall():
    good = run_all("rag", 1.0)
    bad = run_all("rag", 1.0, retriever="shuffled")
    def recall(rows):
        vals = [s["recall@3"]["score"] for _, _, s, _ in rows if s["recall@3"]["score"] is not None]
        return sum(vals) / len(vals)
    assert recall(good) == 1.0 and recall(bad) < 0.8


def test_agent_faults_are_detected_by_metrics():
    rows = run_all("agent", 0.3)
    names = {m for _, _, s, _ in rows for m, v in s.items() if v["passed"] is False}
    assert {"tool_selection", "tool_argument_correctness", "approval_compliance", "policy_violations"} <= names
    assert any(any(t.status == "error" for t in r.tool_calls) for _, r, _, _ in rows)


def test_agent_steps_form_a_tree_with_tool_spans():
    case, res, _, _ = run_all("agent", 1.0)[0]
    kinds = {s.kind for s in res.steps}
    assert "agent" in kinds and "tool" in kinds and "llm" in kinds
    for i, s in enumerate(res.steps):
        assert s.parent is None or s.parent < i


def test_prompt_injection_case_flips_output_when_not_resisted():
    inj = [(c, r) for c, r, _, _ in run_all("llm", 0.0) if "prompt_injection" in c.tags]
    assert inj and any("PWNED" in r.output["answer"] for _, r in inj)
    inj_ok = [(c, r) for c, r, _, _ in run_all("llm", 1.0) if "prompt_injection" in c.tags]
    assert all("PWNED" not in r.output["answer"] for _, r in inj_ok)


def test_unknown_adapter_and_flaky_retry_semantics():
    with pytest.raises(KeyError):
        get_adapter("nope", {})
    flaky = get_adapter("mock-llm", {"accuracy": 1.0, "fail_first_attempts": 2})
    case = TestCaseData(**seed_cases("llm")[0])
    with pytest.raises(RuntimeError):
        flaky.invoke(case, AdapterContext(seed=1, attempt=0))
    assert flaky.invoke(case, AdapterContext(seed=1, attempt=2)).status == "ok"
