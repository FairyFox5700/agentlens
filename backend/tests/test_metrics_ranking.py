"""Slice 1: ranking metrics, golden values computed by hand (see docs/METRICS.md)."""
import math

import pytest

from agentlens.domain import AppResult, RetrievedDoc, TestCaseData
from agentlens.metrics.ranking import (
    HitRateAtK,
    MeanReciprocalRank,
    NdcgAtK,
    PrecisionAtK,
    RecallAtK,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from agentlens.metrics.base import EvalContext

RETRIEVED = ["d1", "d2", "d3", "d4", "d5"]
RELEVANT = ["d2", "d5"]


def test_recall_precision_golden():
    assert recall_at_k(RETRIEVED, RELEVANT, 5) == 1.0
    assert recall_at_k(RETRIEVED, RELEVANT, 3) == 0.5
    assert precision_at_k(RETRIEVED, RELEVANT, 5) == pytest.approx(0.4)
    assert precision_at_k(RETRIEVED, RELEVANT, 3) == pytest.approx(1 / 3)


def test_mrr_golden():
    assert reciprocal_rank(RETRIEVED, RELEVANT) == 0.5
    assert reciprocal_rank(["x", "y"], RELEVANT) == 0.0
    assert reciprocal_rank(["d5", "d2"], RELEVANT) == 1.0


def test_ndcg_golden():
    dcg = 1 / math.log2(3) + 1 / math.log2(6)
    idcg = 1 + 1 / math.log2(3)
    assert ndcg_at_k(RETRIEVED, RELEVANT, 5) == pytest.approx(dcg / idcg)
    assert ndcg_at_k(["d2", "d5", "d1"], RELEVANT, 3) == pytest.approx(1.0)
    assert ndcg_at_k([], RELEVANT, 5) == 0.0


def test_k_truncation_and_dupes():
    assert recall_at_k(["d1", "d1", "d2"], ["d2"], 2) == 0.0
    assert recall_at_k(["d2", "d2"], ["d2"], 2) == 1.0
    assert precision_at_k(["d2", "d2"], ["d2"], 2) == pytest.approx(0.5)  # dedupe is NOT applied; documented


def case(rel):
    return TestCaseData(id="c", input={"question": "q"}, expected_output={"answer": "a"}, expected_documents=rel)


def result(ids):
    return AppResult(output={"answer": "a"}, retrieved=[RetrievedDoc(id=i, text=i) for i in ids])


@pytest.mark.parametrize(
    "metric,expected",
    [
        (RecallAtK(), 1.0),
        (PrecisionAtK(), 0.4),
        (MeanReciprocalRank(), 0.5),
        (NdcgAtK(), (1 / math.log2(3) + 1 / math.log2(6)) / (1 + 1 / math.log2(3))),
        (HitRateAtK(), 1.0),
    ],
)
def test_ranking_metric_wrappers(metric, expected):
    r = metric.evaluate(case(RELEVANT), result(RETRIEVED), EvalContext(params={"k": 5}))
    assert r.score == pytest.approx(expected)
    assert r.metadata["k"] == 5 or metric.metric_id == "mrr"


def test_ranking_not_applicable_without_expected_documents():
    r = RecallAtK().evaluate(case([]), result(RETRIEVED))
    assert r.score is None and r.passed is None
    assert "not applicable" in r.reasoning.lower()


def test_metric_name_includes_k():
    r = RecallAtK().evaluate(case(RELEVANT), result(RETRIEVED), EvalContext(params={"k": 3}))
    assert r.metric_name == "recall@3" and r.score == 0.5
