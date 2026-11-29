# Evaluation guide

## Concepts

| Concept | Meaning |
| --- | --- |
| **Dataset** | A named set of test cases for one application type (`llm`, `rag`, `agent`). Optional `source`: `live` or `seeded_demo`. |
| **Dataset version** | Immutable snapshot, content-addressed by SHA-256 of canonical JSON (sorted keys, NFC strings). Re-submitting identical content returns the existing version (`deduplicated: true`). Updates are enforced immutable by database triggers. |
| **Application / version** | A registered system under test with a frozen config: `adapter`, `model`, `prompt_version`, `params`. |
| **Experiment** | One run of one application config against one pinned dataset version. Stores a frozen config snapshot, seed and results digest. |
| **Evaluation result** | Per-case output, retrieved docs, tool calls, per-metric score with `reasoning` and `evidence`, latency, tokens, retries and a `trace_id`. |
| **Baseline** | Another completed experiment on the same dataset version and application type. |

## Test case schema

```json
{
  "id": "rag_007",
  "input": {"question": "..."},
  "expected_output": {"answer": "..."},
  "expected_documents": ["doc_12"],
  "expected_tool_calls": [{"name": "crm_lookup", "arguments": {"company": "acme"}}],
  "metadata": {"allowed_tools": ["crm_lookup"]},
  "tags": ["numeric", "distractor_heavy"]
}
```

IDs must be unique within a dataset; invalid cases are rejected with 422 and nothing is stored. JSONL import reports the offending line numbers.

## Workflow

1. **Create a dataset** – `POST /api/datasets` (or `/import` with `json`/`jsonl`). Mark synthetic data `"source": "seeded_demo"`.
2. **Create an experiment** – `POST /api/experiments` with `dataset_id`, `application` (adapter + params) *or* `application_version_id`, optional `evaluation.metrics`, `run_config` (`workers`, `timeout_ms`, `max_retries`, `batch_size`), `seed`, `baseline_experiment_id`, `regression_policy`.
3. **Run** – `POST /api/experiments/{id}/run` → `202 queued`. Poll `GET /api/experiments/{id}` (the UI polls every 2 s while `queued`/`running`).
4. **Inspect** – metrics, per-case results (`?passed=false`, `?status=error`), correlated traces.
5. **Compare** – `GET /api/experiments/{id}/comparison[?baseline_id=...]`. If the candidate has a baseline a report is stored automatically and listed in the regression center.
6. **Operate** – `cancel` keeps partial results (`partial: true`), `retry-failed` re-runs only failed cases, running twice is `409 invalid_state`.

## Interpreting results

* **Pass rate** is the fraction of cases passing *all gating* metrics for the application type; individual metric scores show why.
* A metric that does not apply to a case (e.g. Recall@K without expected documents) is `null`/not applicable, never counted as zero.
* Failed/timed-out cases are recorded, counted in `failure_rate`/`timeout_rate` and do not abort the run.
* `results_digest` is identical for identical config + dataset + seed regardless of worker count. Different seed ⇒ different digest.
* **Cost** is `null` ("Not configured" in the UI) unless the backend has pricing configured for the model. Nothing is guessed.

## Reading a regression report

```mermaid
flowchart TD
  A["Candidate completes with baseline"] --> B{"Same dataset version,<br/>same type, both completed?"}
  B -- no --> X["409 dataset_mismatch / experiment_not_completed"]
  B -- yes --> C["Per metric: delta vs baseline<br/>(absolute for quality, relative for latency/tokens)"]
  C --> D{"n >= min_samples?"}
  D -- no --> E["status = insufficient_data<br/>no p-value, significant=false"]
  D -- yes --> F["Paired z-test on per-case scores<br/>p-value + 95% CI"]
  F --> G{"Threshold exceeded?"}
  E --> H
  G -- "worse by >= threshold" --> R["regressed"]
  G -- "better by >= threshold" --> I["improved"]
  G -- otherwise --> N["unchanged"]
  R --> H["Aggregate verdict:<br/>regression / improvement / no_change / inconclusive"]
  I --> H
  N --> H
  H --> J["Flips: pass-to-fail, fail-to-pass, unchanged<br/>affected cases with trace ids"]
  J --> K["Persist RegressionReport<br/>(listed in Regression center)"]
```

* `verdict`: `regression`, `improvement`, `no_change`, or `inconclusive` (too few samples to decide).
* Per-metric `status` can be `regressed` while `significant` is `false`: the threshold was exceeded but the evidence is weak. The UI shows both; treat as *flagged, not confirmed*.
* `flips` counts cases that changed pass state; `affected_cases` links to baseline and candidate traces so you can compare failures side by side.
* `config_diff` lists exactly which application/eval config values differ.

## Seeded demo vs live

Seeded demo experiments run the 120-case corpus (40 LLM / 40 RAG / 40 agent) against deterministic mock applications whose `accuracy` parameter degrades behaviour in a reproducible, nested way. They demonstrate the pipeline and are always labelled `seeded_demo`. They are **not** measurements of any real model. Live data are experiments you create against real adapters and traces ingested from real applications.
