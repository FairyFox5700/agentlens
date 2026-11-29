# Data model

```mermaid
erDiagram
  ORGANIZATION ||--o{ API_KEY : has
  ORGANIZATION ||--o{ DATASET : owns
  ORGANIZATION ||--o{ APPLICATION : owns
  ORGANIZATION ||--o{ EXPERIMENT : owns
  ORGANIZATION ||--o{ TRACE : owns
  ORGANIZATION ||--o{ REGRESSION_REPORT : owns
  ORGANIZATION ||--o{ ALERT_RULE : owns
  DATASET ||--|{ DATASET_VERSION : "immutable versions"
  DATASET_VERSION ||--|{ TEST_CASE : contains
  APPLICATION ||--o{ APPLICATION_VERSION : has
  EXPERIMENT }o--|| DATASET_VERSION : "pins"
  EXPERIMENT }o--o| APPLICATION_VERSION : "snapshots config of"
  EXPERIMENT }o--o| EXPERIMENT : "baseline"
  EXPERIMENT ||--o{ EVALUATION_RESULT : produces
  EXPERIMENT ||--o{ EXPERIMENT_METRIC : aggregates
  EVALUATION_RESULT }o--o| TRACE : "trace_id"
  TRACE ||--|{ SPAN : contains
  REGRESSION_REPORT }o--|| EXPERIMENT : candidate
  REGRESSION_REPORT }o--|| EXPERIMENT : baseline
  ALERT_RULE ||--o{ ALERT_EVENT : fires
```

* All primary keys are UUID strings (portable between SQLite and PostgreSQL); JSON columns use `JSONB` on PostgreSQL.
* Every top-level entity has `org_id`; every query filters by it (tenant isolation tests cover each resource).
* `dataset_versions` and `test_cases` are immutable: database triggers abort `UPDATE`/`DELETE` on both SQLite and PostgreSQL. Uniqueness: `(dataset_id, version)` and `(dataset_id, content_hash)`.
* `experiments` snapshot `app_config`, `eval_config`, `run_config`, `regression_policy` and `config_hash`, pin `dataset_version_id`, and store `seed`, `results_digest`, `attempts`, `cancel_requested`.
* `evaluation_results` are unique per `(experiment_id, case_id)`; `trace_id` links to `traces.trace_id`.
* `experiment_metrics(experiment_id, name)` stores `value` (nullable), `n`, `direction`, `kind`.
* `traces` unique per `(org_id, trace_id)`; denormalized aggregates (`duration_ms`, `span_count`, `error_count`, tokens). `origin` is `experiment` or `ingest`; `source` is `live` or `seeded_demo`.
* `spans` store OTel GenAI attributes in typed columns (`kind`, `operation`, `agent_name`, `tool_name`, `model_*`, tokens, `retry_count`, `cost_estimate`) plus redacted `attributes`/`events`.
* `audit_events` record dataset/experiment mutations with the API key id.
* Retention: `AGENTLENS_RETENTION_DAYS` (default 30) purges expired traces.

Source of truth: `backend/agentlens/models.py`.
