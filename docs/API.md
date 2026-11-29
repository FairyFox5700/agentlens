# API

Base URL `http://localhost:8000`. OpenAPI/Swagger: `/docs`. All `/api/**` and `/v1/**` routes require a tenant API key via `X-API-Key: <key>` or `Authorization: Bearer <key>`; `/healthz`, `/readyz` and the docs are open. Every query is scoped to the key's organization; other tenants' resources return `404`.

**Errors** use one envelope: `{"error": {"code": "...", "message": "...", "details": ...}}` – e.g. `unauthorized` (401), `not_found` (404), `conflict`/`invalid_state`/`dataset_mismatch`/`experiment_not_completed` (409), `validation_error` (422), `payload_too_large` (413), `queue_unavailable` (503).

**Lists** return `{items, total, limit, offset}`; `limit` 1–200 (cases: 1–1000).

## Contract status

* **Implemented and covered by `backend/tests/` (230+ tests):** every route in this document, plus `POST /api/demo/seed` and `GET /api/demo/status` (seeded-demo helpers; all data they create is labelled `seeded_demo`).
* Not implemented: PUT/PATCH/DELETE on dataset versions or cases (immutable by design), OTLP gRPC/protobuf ingest (JSON only; the Collector config converts), Prometheus `/metrics` on the backend.

## Ops
`GET /healthz` · `GET /readyz` (DB check, returns `execution_mode`)

## Datasets
| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/datasets` | `{name, description?, application_type, cases[], source?, note?}` → 201 |
| GET | `/api/datasets` | `?application_type&limit&offset` |
| GET | `/api/datasets/{id}` | |
| GET/POST | `/api/datasets/{id}/versions` | POST `{cases}` or `{edits:{upsert,remove}}`, `note`; identical content → 200 `deduplicated` |
| POST | `/api/datasets/{id}/import` | `{format: json\|jsonl, content}`; line-numbered errors |
| POST | `/api/datasets/{id}/duplicate` | `{name}` |
| GET | `/api/datasets/{id}/versions/{v}/cases` | `?tag&limit&offset` |
| GET | `/api/datasets/{id}/versions/{v}/export` | `?format=json\|jsonl` |

## Applications and evaluators
`POST/GET /api/applications`, `POST /api/applications/{id}/versions`, `POST/GET /api/evaluators` (`{builtin[], custom[]}`).

## Experiments
| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/experiments` | see [Evaluation guide](EVALUATION_GUIDE.md); 201 `status: created` |
| GET | `/api/experiments` | `?status&application_type&dataset_id&limit&offset` |
| GET | `/api/experiments/{id}` | includes `metrics[]`, `partial`, `regression_report_id` |
| POST | `/api/experiments/{id}/run` | 202; 409 if already run; 503 if broker down |
| POST | `/api/experiments/{id}/cancel` | |
| POST | `/api/experiments/{id}/retry-failed` | |
| GET | `/api/experiments/{id}/results` | `?passed&status&limit&offset` |
| GET | `/api/experiments/{id}/comparison` | `?baseline_id` (defaults to recorded baseline; 400 if none) |
| GET | `/api/metrics` | `?experiment_id` – derived from stored experiment metrics |

## Regressions
`GET /api/regressions` (`?verdict`), `GET /api/regressions/{id}` → `{id, candidate_experiment_id, baseline_experiment_id, verdict, severity, report, created_at}`.

## Traces
| Method | Path | Notes |
| --- | --- | --- |
| POST | `/v1/traces/ingest` (alias `/v1/traces`) | OTLP/JSON `resourceSpans`; partial acceptance `{accepted_spans, rejected_spans, errors[], redactions, content_attributes_dropped}`; idempotent; 413 over `max_ingest_spans` |
| GET | `/api/traces` | `?status&application_id&agent&operation&min_duration_ms&trace_id&experiment_id&since&limit&offset` |
| GET | `/api/traces/{trace_id}` | trace + `spans[]` (with `start_offset_ms`, `duration_ms`), `root_cause`, `evaluation` |
| GET | `/api/traces/{trace_id}/spans` | |

## Dashboard and alerts
`GET /api/dashboard/summary?window_days&since` – fields consumed by the UI: `data_source` (`empty|live|seeded_demo|mixed`), `experiments{total,by_status}`, `datasets`, `applications`, `avg_quality_score`, `hallucination_rate`, `traces{total,p95_ms,error_rate,source_breakdown{live,seeded_demo}}`, `llm_requests`, `regression_count`, `active_alerts`, `estimated_cost_usd`, `recent_experiments`, `recent_regressions`, `source_breakdown{live,seeded_demo}`. The top-level breakdown covers experiments plus traces; the nested breakdown covers traces only. Empty database ⇒ zeros/`null`, never fabricated numbers.

`POST/GET /api/alerts/rules`, `POST /api/alerts/evaluate` (`{now?}`), `GET /api/alerts?status=active|resolved`, `POST /api/alerts/{id}/resolve`.

## Frontend proxy
The browser calls `/api/agentlens/<path>` which the Next.js server forwards to `<AGENTLENS_API_URL>/api/<path>` with the API key attached. Only `GET`/`POST` are allowed. `/api/status` returns `{apiUrl, apiKeyConfigured, backend, database?, executionMode?}`.

## Example

```bash
KEY=al_xxx
curl -s -H "X-API-Key: $KEY" http://localhost:8000/api/dashboard/summary
```
