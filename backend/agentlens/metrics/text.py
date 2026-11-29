"""Exact match, containment, token F1, lexical cosine. All pure and deterministic."""
from __future__ import annotations

import math
import re
import string
from collections import Counter

from agentlens.domain import AppResult, TestCaseData
from agentlens.metrics.base import EvalContext, Metric, MetricResult, answer_of

_ARTICLES = re.compile(r"\b(a|an|the)\b")
_PUNCT = str.maketrans("", "", string.punctuation)


def normalize_text(s: str) -> str:
    s = s.lower().translate(_PUNCT)
    s = _ARTICLES.sub(" ", s)
    return " ".join(s.split())


def tokens(s: str) -> list[str]:
    n = normalize_text(s)
    return n.split() if n else []


def token_f1_score(pred: str, truth: str) -> float:
    p, t = tokens(pred), tokens(truth)
    if not p and not t:
        return 1.0
    if not p or not t:
        return 0.0
    common = sum((Counter(p) & Counter(t)).values())
    if common == 0:
        return 0.0
    precision, recall = common / len(p), common / len(t)
    return 2 * precision * recall / (precision + recall)


def cosine_similarity(a: str, b: str) -> float:
    ca, cb = Counter(tokens(a)), Counter(tokens(b))
    if not ca or not cb:
        return 1.0 if not ca and not cb else 0.0
    dot = sum(ca[k] * cb[k] for k in ca.keys() & cb.keys())
    na = math.sqrt(sum(v * v for v in ca.values()))
    nb = math.sqrt(sum(v * v for v in cb.values()))
    return dot / (na * nb)


class ExactMatch(Metric):
    metric_id = "exact_match"
    evaluator_name = "Exact match"
    description = "1.0 when the normalized answer equals the normalized expected answer (case, punctuation, articles ignored)."

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp, got = answer_of(case.expected_output), answer_of(result.output)
        ok = normalize_text(exp) == normalize_text(got)
        return self.make(1.0 if ok else 0.0, ctx, reasoning="normalized strings equal" if ok else
                         f"expected {exp!r}, got {got!r}")


class Contains(Metric):
    metric_id = "contains"
    evaluator_name = "Answer contains expected"
    description = "1.0 when the normalized expected answer appears inside the normalized answer."

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp, got = normalize_text(answer_of(case.expected_output)), normalize_text(answer_of(result.output))
        ok = bool(exp) and exp in got
        return self.make(1.0 if ok else 0.0, ctx, reasoning="expected answer found" if ok else "expected answer not found")


class TokenF1(Metric):
    metric_id = "token_f1"
    evaluator_name = "Token F1"
    description = "SQuAD-style F1 over normalized token multisets between answer and expected answer."
    threshold = 0.5

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        exp, got = answer_of(case.expected_output), answer_of(result.output)
        s = token_f1_score(got, exp)
        return self.make(s, ctx, reasoning=f"token F1 {s:.3f}")


class LexicalCosine(Metric):
    metric_id = "lexical_cosine"
    evaluator_name = "Lexical cosine similarity"
    description = ("Cosine similarity of token count vectors. A deterministic lexical stand-in; "
                   "NOT an embedding-based semantic similarity (see docs/METRICS.md gaps).")
    threshold = 0.5

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        s = cosine_similarity(answer_of(result.output), answer_of(case.expected_output))
        return self.make(s, ctx, reasoning=f"cosine {s:.3f}")
