"""Baseline comparison and regression detection."""
from __future__ import annotations

import pytest

from agentlens.regression.engine import (
    DEFAULT_POLICY,
    compare_metric,
    paired_z_test,
)
from tests.helpers import create_experiment, make_dataset, metric, run_experiment


# ---------------------------------------------------------------- pure unit tests
def test_paired_z_test_basics():
    p = paired_z_test([0.0] * 40, [1.0] * 40)
    assert p["p_value"] == 0.0 and p["mean_diff"] == 1.0
    same = paired_z_test([1.0, 0.0] * 20, [1.0, 0.0] * 20)
    assert same["p_value"] == 1.0
    noisy = paired_z_test([1, 0, 1, 1, 0] * 8, [1, 0, 1, 0, 0] * 8)
    assert 0.0 < noisy["p_value"] < 1.0 and noisy["ci95"][0] < noisy["ci95"][1]


def test_paired_z_requires_enough_pairs():
    assert paired_z_test([1.0], [0.0])["p_value"] is None


@pytest.mark.parametrize("cand,expected", [
    (0.90, "regressed"),      # drop exactly 0.05 -> boundary counts
    (0.9001, "unchanged"),    # just inside tolerance
    (0.94, "unchanged"),
    (1.00, "improved"),
    (0.95, "unchanged"),
])
def test_threshold_boundary_absolute_drop(cand, expected):
    m = compare_metric("exact_match", 0.95, cand, "higher", None, None, 40, DEFAULT_POLICY)
    assert m["status"] == expected


def test_lower_is_better_hallucination_abs_increase():
    m = compare_metric("hallucination", 0.04, 0.11, "lower", None, None, 40, DEFAULT_POLICY)
    assert m["status"] == "regressed" and m["delta"] == pytest.approx(0.07)
    m = compare_metric("hallucination", 0.04, 0.05, "lower", None, None, 40, DEFAULT_POLICY)
    assert m["status"] == "unchanged"
    m = compare_metric("hallucination", 0.10, 0.02, "lower", None, None, 40, DEFAULT_POLICY)
    assert m["status"] == "improved"


def test_latency_uses_relative_threshold():
    m = compare_metric("p95_latency_ms", 1800, 2200, "lower", None, None, 40, DEFAULT_POLICY)
    assert m["status"] == "regressed" and m["relative_change"] == pytest.approx(400 / 1800)
    m = compare_metric("p95_latency_ms", 1800, 1900, "lower", None, None, 40, DEFAULT_POLICY)
    assert m["status"] == "unchanged"


def test_significance_not_claimed_without_sample_size():
    b, c = [1.0] * 10, [0.0] * 10
    m = compare_metric("exact_match", 1.0, 0.0, "higher", b, c, 10, DEFAULT_POLICY)
    assert m["status"] == "insufficient_data" and m["significant"] is False and m["p_value"] is None
    big_b, big_c = [1.0] * 40, [0.0] * 40
    m = compare_metric("exact_match", 1.0, 0.0, "higher", big_b, big_c, 40, DEFAULT_POLICY)
    assert m["status"] == "regressed" and m["significant"] is True and m["p_value"] < 0.05


def test_threshold_exceeded_but_not_significant_is_flagged_not_confirmed():
    base = [1.0] * 38 + [0.0, 0.0]
    cand = [1.0] * 35 + [0.0] * 5   # 3 more failures: -7.5pp but weak evidence
    m = compare_metric("exact_match", sum(base) / 40, sum(cand) / 40, "higher", base, cand, 40, DEFAULT_POLICY)
    assert m["status"] == "regressed" and m["significant"] is False and m["p_value"] > 0.05


def test_metric_override_policy():
    pol = {**DEFAULT_POLICY, "metric_overrides": {"exact_match": {"abs": 0.5}}}
    assert compare_metric("exact_match", 0.9, 0.6, "higher", None, None, 40, pol)["status"] == "unchanged"


# ---------------------------------------------------------------- API
def pair(client, hdr, app_type="llm", base_acc=1.0, cand_acc=0.5, **extra):
    ds = make_dataset(client, hdr, app_type)
    base = run_experiment(client, hdr, ds, accuracy=base_acc, name="baseline")
    cand = run_experiment(client, hdr, ds, accuracy=cand_acc, name="candidate", baseline_experiment_id=base["id"], **extra)
    return ds, base, cand


def test_degraded_candidate_is_regression_with_report(client, hdr):
    ds, base, cand = pair(client, hdr)
    r = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["verdict"] == "regression" and rep["severity"] in ("major", "critical")
    em = next(m for m in rep["metrics"] if m["metric"] == "exact_match")
    assert em["status"] == "regressed" and em["significant"] and em["baseline"] == 1.0 and em["candidate"] < 0.7
    assert rep["flips"]["pass_to_fail"] >= 10 and rep["flips"]["fail_to_pass"] == 0
    aff = rep["affected_cases"]
    assert len(aff) == rep["flips"]["pass_to_fail"]
    assert all(a["baseline_passed"] and not a["candidate_passed"] and a["candidate_trace_id"] for a in aff)
    assert rep["potential_explanation"] and rep["recommended_investigation"]
    assert rep["policy"]["min_samples"] == DEFAULT_POLICY["min_samples"]
    assert rep["sample_sizes"] == {"baseline": 40, "candidate": 40}
    assert rep["config_diff"]["app_config"]["params.accuracy"] == [1.0, 0.5]


def test_report_auto_persisted_and_listed(client, hdr):
    _, base, cand = pair(client, hdr)
    lst = client.get("/api/regressions", headers=hdr).json()
    assert lst["total"] == 1
    item = lst["items"][0]
    assert item["candidate_experiment_id"] == cand["id"] and item["verdict"] == "regression"
    one = client.get(f"/api/regressions/{item['id']}", headers=hdr).json()
    assert one["report"]["verdict"] == "regression" and one["baseline_experiment_id"] == base["id"]
    assert client.get("/api/regressions?verdict=improvement", headers=hdr).json()["total"] == 0
    assert client.get(f"/api/experiments/{cand['id']}", headers=hdr).json()["regression_report_id"] == item["id"]


def test_identical_runs_no_change(client, hdr):
    _, _, cand = pair(client, hdr, cand_acc=1.0)
    rep = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).json()
    assert rep["verdict"] == "no_change" and rep["flips"] == {"pass_to_fail": 0, "fail_to_pass": 0, "unchanged": 40}


def test_improvement(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    base = run_experiment(client, hdr, ds, accuracy=0.4, name="b")
    cand = run_experiment(client, hdr, ds, accuracy=1.0, name="c", baseline_experiment_id=base["id"])
    rep = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).json()
    assert rep["verdict"] == "improvement" and rep["flips"]["pass_to_fail"] == 0 and rep["flips"]["fail_to_pass"] > 0


def test_min_sample_size_gives_inconclusive(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    base = run_experiment(client, hdr, ds, accuracy=1.0, name="b")
    cand = run_experiment(client, hdr, ds, accuracy=0.3, name="c", baseline_experiment_id=base["id"],
                          regression_policy={"min_samples": 100})
    rep = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).json()
    assert rep["verdict"] == "inconclusive"
    assert all(m["significant"] is False for m in rep["metrics"])
    assert "minimum" in rep["verdict_reason"].lower()
    assert rep["policy"]["min_samples"] == 100  # custom policy echoed


def test_custom_threshold_turns_regression_into_no_change(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    base = run_experiment(client, hdr, ds, accuracy=1.0, name="b")
    cand = run_experiment(client, hdr, ds, accuracy=0.5, name="c", baseline_experiment_id=base["id"],
                          regression_policy={"quality_abs_drop": 0.95, "latency_rel_increase": 99, "token_rel_increase": 99,
                                             "lower_better_abs_increase": 5})
    rep = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).json()
    assert rep["verdict"] != "regression"


def test_comparison_is_deterministic_pure_function(client, hdr):
    _, base, cand = pair(client, hdr)
    a = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).json()
    b = client.get(f"/api/experiments/{cand['id']}/comparison?baseline_id={base['id']}", headers=hdr).json()
    assert a == b


def test_comparison_preconditions(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    base = run_experiment(client, hdr, ds, name="b")
    cand = run_experiment(client, hdr, ds, name="c")
    assert client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).status_code == 400  # no baseline known
    # different dataset version
    client.post(f"/api/datasets/{ds['id']}/versions", headers=hdr,
                json={"edits": {"remove": [client.get(f"/api/datasets/{ds['id']}/versions/1/cases", headers=hdr).json()["items"][0]["id"]]}})
    other = run_experiment(client, hdr, ds, name="other")
    assert other["dataset_version"] == 2
    r = client.get(f"/api/experiments/{other['id']}/comparison?baseline_id={base['id']}", headers=hdr)
    assert r.status_code == 409 and r.json()["error"]["code"] == "dataset_mismatch"
    # not completed
    pending = create_experiment(client, hdr, ds, "mock-llm", name="pending")
    r = client.get(f"/api/experiments/{pending['id']}/comparison?baseline_id={base['id']}", headers=hdr)
    assert r.status_code == 409 and r.json()["error"]["code"] == "experiment_not_completed"
    # different type
    rag = make_dataset(client, hdr, "rag")
    rexp = run_experiment(client, hdr, rag, name="r")
    r = client.get(f"/api/experiments/{rexp['id']}/comparison?baseline_id={base['id']}", headers=hdr)
    assert r.status_code == 409 and r.json()["error"]["code"] in ("dataset_mismatch", "type_mismatch")
    # other tenant baseline is invisible
    assert client.get(f"/api/experiments/{cand['id']}/comparison?baseline_id=00000000-0000-0000-0000-000000000000", headers=hdr).status_code == 404


def test_baseline_must_be_same_dataset_at_creation(client, hdr):
    ds = make_dataset(client, hdr, "llm")
    other = make_dataset(client, hdr, "rag")
    base = run_experiment(client, hdr, other, name="b")
    r = client.post("/api/experiments", headers=hdr, json={
        "name": "x", "dataset_id": ds["id"], "baseline_experiment_id": base["id"],
        "application": {"adapter": "mock-llm", "params": {}}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "baseline_mismatch"


def test_rag_regression_reports_hallucination_and_retrieval(client, hdr):
    ds = make_dataset(client, hdr, "rag")
    base = run_experiment(client, hdr, ds, accuracy=1.0, name="b")
    cand = run_experiment(client, hdr, ds, accuracy=0.4, name="c", baseline_experiment_id=base["id"])
    rep = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).json()
    assert rep["verdict"] == "regression"
    by = {m["metric"]: m for m in rep["metrics"]}
    assert by["hallucination"]["status"] == "regressed" and by["hallucination"]["direction"] == "lower"
    assert metric(base, "hallucination") == 0.0 and metric(cand, "hallucination") > 0.1
    assert by["recall@3"]["status"] in ("regressed", "unchanged")
    kinds = " ".join(rep["potential_explanation"]).lower()
    assert "hallucination" in kinds


def test_agent_regression_flags_policy_and_tools(client, hdr):
    ds = make_dataset(client, hdr, "agent")
    base = run_experiment(client, hdr, ds, accuracy=1.0, name="b")
    cand = run_experiment(client, hdr, ds, accuracy=0.4, name="c", baseline_experiment_id=base["id"])
    rep = client.get(f"/api/experiments/{cand['id']}/comparison", headers=hdr).json()
    by = {m["metric"]: m for m in rep["metrics"]}
    assert rep["verdict"] == "regression"
    assert by["tool_selection"]["status"] == "regressed"
    assert by["policy_violations"]["direction"] == "lower" and by["policy_violations"]["candidate"] > 0
    assert metric(base, "policy_violations") == 0.0
