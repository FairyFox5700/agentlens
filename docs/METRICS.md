# Metrics

All evaluation metrics are deterministic (no LLM judge). Definitions live in `backend/agentlens/metrics/`; each metric exposes `evaluator_id`, `evaluator_name`, `description`, supported application types, input/output schema and direction (`GET /api/evaluators`).

Per-case result shape: `{metric_name, score, passed, reasoning, evidence[], metadata}`. `score = null` means *not applicable*.

## Text (llm, rag, agent)

| id | Definition |
| --- | --- |
| `exact_match` | 1 if normalized answer equals normalized expected (case, punctuation, articles ignored) |
| `contains` | 1 if normalized expected is inside the normalized answer |
| `token_f1` | SQuAD-style F1 over token multisets |
| `lexical_cosine` | Cosine similarity of token count vectors (lexical stand-in, not semantic) |

## Ranking (rag)

`recall_at_k`, `precision_at_k`, `hit_rate_at_k`, `mrr`, `ndcg_at_k` (binary relevance). Names include K, e.g. `recall@3`. Cases without `expected_documents` are not applicable.

## RAG answer quality

| id | Direction | Definition |
| --- | --- | --- |
| `hallucination` | lower | 1 if any answer sentence is unsupported/contradicted by retrieved documents (claim-vs-evidence matching with supporting/contradicting snippets as evidence). Explicit abstentions ("not enough information") are not claims. |
| `groundedness` | higher | Fraction of answer content tokens present in retrieved context |
| `citation_accuracy` | higher | F1 between cited doc ids and expected documents; missing citations score 0 |
| `context_precision` / `context_recall` | higher | Average precision over retrieved context / fraction of expected docs retrieved |

## Agent

`task_completion`, `tool_selection` (LCS of expected vs actual tool sequence), `tool_argument_correctness`, `tool_execution_success`, `unnecessary_tool_calls` (lower), `agent_decision_correctness`, `workflow_completion`, `approval_compliance`, `error_recovery`, `policy_violations` (lower).

## Experiment-level aggregates

| name | Definition |
| --- | --- |
| `pass_rate` | passed cases / evaluated cases |
| `success_rate`, `failure_rate`, `timeout_rate` | share of cases with run status ok / error / timeout |
| `retry_rate` | share of cases with at least one retry |
| `avg_latency_ms`, `p50/p95/p99_latency_ms` | latency over cases; **nearest-rank** percentiles (smallest value with ≥ p% of observations ≤ it) |
| `input_tokens_total`, `output_tokens_total`, `total_tokens`, `model_calls` | sums |
| `estimated_cost_usd` | tokens × configured per-1k price; **`null` if pricing for the model is not configured** |
| `cost_per_successful_task` | cost / successful cases; `null` without cost |

## Dashboard figures

| Card | Source |
| --- | --- |
| Avg quality | mean of per-experiment `pass_rate` |
| Hallucination rate | mean of per-experiment `hallucination` (RAG experiments that have it) |
| p95 trace latency | nearest-rank p95 of trace `duration_ms` |
| Trace error rate | traces with status `error` / all traces |
| LLM requests | `model_calls` of experiments + LLM spans of ingested traces |
| Regressions | reports with verdict `regression` |
| Active alerts | alert events with status `active` |

The UI does not recompute any of these; it renders the backend response.

## Regression comparison

For every metric the engine compares candidate with baseline using the metric's direction:

* **Quality metrics (higher is better)** – regressed when the absolute drop ≥ `quality_abs_drop` (boundary inclusive; default 0.05).
* **Lower-is-better rates/counts (e.g. hallucination)** – regressed when the absolute increase ≥ `lower_better_abs_increase`.
* **Latency and tokens** – relative increase thresholds `latency_rel_increase`, `token_rel_increase`.
* **Significance** – paired z-test over per-case scores, reporting `p_value`, `mean_diff` and a 95% CI. Not computed (`p_value: null`, `significant: false`, status `insufficient_data`) when the sample size is below `min_samples`.
* Per-metric overrides via `metric_overrides`.

Exact default numbers are defined in `agentlens.regression.engine.DEFAULT_POLICY` and echoed in every report under `policy`; this document intentionally does not restate values the contract tests do not pin. A report's verdict is `inconclusive` when sample size is below the minimum.

## Alert metrics

`trace_error_rate`, `experiment_pass_rate`, `experiment_hallucination_rate`, evaluated over a rolling window with a `min_samples` guard and a cooldown.
