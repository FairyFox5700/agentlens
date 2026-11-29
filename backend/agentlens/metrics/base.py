"""Common evaluator interface (evaluator_id, name, description, schemas, evaluate)."""
from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, Field

from agentlens.domain import AppResult, TestCaseData


class MetricResult(BaseModel):
    metric_name: str
    score: float | None = None
    passed: bool | None = None
    reasoning: str = ""
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvalContext(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)


_INPUT_SCHEMA = {
    "type": "object",
    "properties": {"case": {"type": "object"}, "result": {"type": "object"}, "params": {"type": "object"}},
    "required": ["case", "result"],
}


class Metric:
    metric_id: ClassVar[str]
    evaluator_name: ClassVar[str]
    description: ClassVar[str]
    supported_application_types: ClassVar[tuple[str, ...]] = ("llm", "rag", "agent")
    direction: ClassVar[str] = "higher"  # "higher" or "lower" is better
    threshold: ClassVar[float] = 1.0  # pass if score >= threshold (higher) / <= threshold (lower)
    deterministic: ClassVar[bool] = True
    input_schema: ClassVar[dict[str, Any]] = _INPUT_SCHEMA
    output_schema: ClassVar[dict[str, Any]] = MetricResult.model_json_schema()

    @property
    def evaluator_id(self) -> str:
        return self.metric_id

    @property
    def metric_name(self) -> str:
        return self.evaluator_name

    def evaluate(self, case: TestCaseData, result: AppResult, ctx: EvalContext | None = None) -> MetricResult:
        raise NotImplementedError

    # helpers -------------------------------------------------------------
    def _thr(self, ctx: EvalContext | None) -> float:
        if ctx and "threshold" in ctx.params:
            return float(ctx.params["threshold"])
        return self.threshold

    def make(self, score: float | None, ctx: EvalContext | None = None, *, name: str | None = None,
             reasoning: str = "", evidence: list[dict[str, Any]] | None = None,
             metadata: dict[str, Any] | None = None) -> MetricResult:
        passed: bool | None
        if score is None:
            passed = None
        elif self.direction == "higher":
            passed = score >= self._thr(ctx) - 1e-12
        else:
            passed = score <= self._thr(ctx) + 1e-12
        return MetricResult(metric_name=name or self.metric_id, score=score, passed=passed,
                            reasoning=reasoning, evidence=evidence or [], metadata=metadata or {})

    def not_applicable(self, why: str, name: str | None = None) -> MetricResult:
        return MetricResult(metric_name=name or self.metric_id, score=None, passed=None,
                            reasoning=f"Not applicable: {why}")


def answer_of(d: dict[str, Any] | None) -> str:
    if not d:
        return ""
    v = d.get("answer", d.get("output", ""))
    return v if isinstance(v, str) else str(v)
