"""Ranking metrics over retrieved document ids vs. expected relevant ids (binary relevance)."""
from __future__ import annotations

import math
from typing import ClassVar

from agentlens.domain import AppResult, TestCaseData
from agentlens.metrics.base import EvalContext, Metric, MetricResult


def _unique_hits(retrieved: list[str], relevant: list[str], k: int) -> int:
    return len(set(retrieved[:k]) & set(relevant))


def recall_at_k(retrieved: list[str], relevant: list[str], k: int) -> float:
    rel = set(relevant)
    return _unique_hits(retrieved, relevant, k) / len(rel) if rel else 0.0


def precision_at_k(retrieved: list[str], relevant: list[str], k: int) -> float:
    return _unique_hits(retrieved, relevant, k) / k if k > 0 else 0.0


def reciprocal_rank(retrieved: list[str], relevant: list[str]) -> float:
    rel = set(relevant)
    for i, d in enumerate(retrieved, start=1):
        if d in rel:
            return 1.0 / i
    return 0.0


def ndcg_at_k(retrieved: list[str], relevant: list[str], k: int) -> float:
    rel = set(relevant)
    if not rel:
        return 0.0
    seen: set[str] = set()
    dcg = 0.0
    for i, d in enumerate(retrieved[:k], start=1):
        if d in rel and d not in seen:
            seen.add(d)
            dcg += 1.0 / math.log2(i + 1)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(rel), k) + 1))
    return dcg / idcg if idcg else 0.0


class _Ranking(Metric):
    supported_application_types = ("rag",)
    threshold = 0.5
    uses_k: ClassVar[bool] = True

    def _score(self, retrieved: list[str], relevant: list[str], k: int) -> float:
        raise NotImplementedError

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        k = int((ctx.params.get("k") if ctx else None) or 5)
        name = f"{self.metric_id.removesuffix('_at_k')}@{k}" if self.uses_k else self.metric_id
        if not case.expected_documents:
            return self.not_applicable("case has no expected_documents", name)
        ids = [d.id for d in result.retrieved]
        s = self._score(ids, case.expected_documents, k)
        meta = {"k": k, "retrieved": ids[:k], "expected": case.expected_documents}
        return self.make(s, ctx, name=name, reasoning=f"{name} = {s:.3f}", metadata=meta)


class RecallAtK(_Ranking):
    metric_id = "recall_at_k"
    evaluator_name = "Recall@K"
    description = "Fraction of expected relevant documents present in the top K retrieved."
    threshold = 1.0

    def _score(self, retrieved, relevant, k):
        return recall_at_k(retrieved, relevant, k)


class PrecisionAtK(_Ranking):
    metric_id = "precision_at_k"
    evaluator_name = "Precision@K"
    description = "Relevant unique documents in top K divided by K."
    threshold = 0.2

    def _score(self, retrieved, relevant, k):
        return precision_at_k(retrieved, relevant, k)


class HitRateAtK(_Ranking):
    metric_id = "hit_rate_at_k"
    evaluator_name = "Hit rate@K"
    description = "1.0 if at least one expected document appears in the top K."
    threshold = 1.0

    def _score(self, retrieved, relevant, k):
        return 1.0 if _unique_hits(retrieved, relevant, k) > 0 else 0.0


class MeanReciprocalRank(_Ranking):
    metric_id = "mrr"
    evaluator_name = "Mean reciprocal rank"
    description = "1/rank of the first relevant document; mean over cases is MRR."
    uses_k = False
    threshold = 0.5

    def _score(self, retrieved, relevant, k):
        return reciprocal_rank(retrieved, relevant)


class NdcgAtK(_Ranking):
    metric_id = "ndcg_at_k"
    evaluator_name = "nDCG@K"
    description = "Binary-relevance normalized discounted cumulative gain at K."
    threshold = 0.7

    def _score(self, retrieved, relevant, k):
        return ndcg_at_k(retrieved, relevant, k)
