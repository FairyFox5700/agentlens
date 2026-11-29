# Architecture

## Components

```mermaid
flowchart LR
  subgraph Clients
    UI["Next.js UI<br/>(browser)"]
    APPS["Instrumented apps<br/>(OTel GenAI SDK)"]
    CLI["curl / scripts"]
  end
  subgraph Frontend["frontend container"]
    PROXY["/api/agentlens/* proxy<br/>adds X-API-Key server-side"]
  end
  subgraph Core["AgentLens core"]
    API["backend (FastAPI)<br/>auth, tenancy, ingest, queries"]
    WORKER["worker (Celery)<br/>experiment executor"]
  end
  PG[("PostgreSQL<br/>datasets, experiments,<br/>traces, spans, alerts")]
  REDIS[("Redis<br/>Celery broker/results")]
  OTEL["otel-collector"]
  PROM["Prometheus"]

  UI --> PROXY --> API
  CLI --> API
  APPS -- OTLP 4317/4318 --> OTEL
  OTEL -- "OTLP/JSON POST /v1/traces" --> API
  OTEL -- "spanmetrics :8889" --> PROM
  API --> PG
  API -- enqueue --> REDIS
  REDIS --> WORKER
  WORKER --> PG
```

| Component | Responsibility |
| --- | --- |
| **frontend** | Next.js app. Browser code only talks to same-origin `/api/agentlens/*`; a server route handler forwards to the backend with `X-API-Key` taken from `AGENTLENS_API_KEY`. `/api/status` reports connectivity (never the key). `/healthz` is the container health check. |
| **backend** | FastAPI. API-key authentication, tenant scoping on every query, dataset/experiment/regression/alert APIs, OTLP/JSON trace ingestion with privacy filtering. |
| **worker** | Celery worker (`acks_late`, `prefetch=1`, queue `agentlens-experiments`) running the experiment executor. In development `AGENTLENS_EXECUTION_MODE=inline` runs it inside the API process. |
| **postgres** | System of record (SQLite is used for tests and local dev). Dataset versions and test cases are protected by immutability triggers. |
| **redis** | Celery broker and result backend. |
| **otel-collector** | Receives OTLP from applications, forwards traces to `POST /v1/traces` (OTLP/JSON, API key header) and derives span metrics for Prometheus. |
| **prometheus** | Scrapes collector span metrics and collector internals. |

## Key design decisions

1. **Backend is the single source of truth.** The frontend has no mock data path and no hardcoded metrics; tests assert that backend numbers are rendered verbatim and that nulls are rendered as `—`.
2. **Secrets stay server-side.** The proxy pattern keeps the API key out of the browser bundle and out of CORS concerns. Proxy only reaches `/api/**` on the configured backend, rejects path traversal and allows `GET`/`POST` only.
3. **Provenance is explicit.** Each dataset, experiment, trace and regression carries `source` (`live` | `seeded_demo`). The dashboard derives `data_source` as `live`, `seeded_demo`, `mixed` or `empty`; the UI shows a badge everywhere and a banner whenever the data is not purely live.
4. **Reproducibility.** Experiments pin a dataset version and freeze the application config; results have a digest independent of worker count; comparisons are pure functions of stored data.
5. **Privacy by default.** Content capture is off; when on, PII/secrets are redacted before storage.
6. **Fail loudly in the UI.** Every data view has loading, empty and error states; error codes from the backend envelope (`{"error": {"code","message","details"}}`) are mapped to actionable hints.

## Request path (UI)

`Browser → /api/agentlens/<path> (Next route handler, adds X-API-Key) → backend /api/<path> → PostgreSQL`.

## Experiment execution

```mermaid
sequenceDiagram
  autonumber
  participant U as UI / client
  participant A as API
  participant Q as Redis (Celery)
  participant W as Worker
  participant DB as PostgreSQL
  U->>A: POST /api/experiments (dataset, application, baseline?)
  A->>DB: pin dataset version, freeze app config (status=created)
  U->>A: POST /api/experiments/{id}/run
  A->>Q: enqueue run (503 queue_unavailable if broker down)
  A-->>U: 202 status=queued
  Q->>W: deliver task (acks_late, prefetch=1)
  W->>DB: claim experiment (duplicate delivery is a no-op)
  loop each batch of cases
    W->>W: invoke adapter, retry/timeout policy
    W->>W: evaluate deterministic metrics
    W->>DB: store EvaluationResult + correlated trace
    W->>DB: check cancel_requested
  end
  W->>DB: aggregate metrics, results_digest, status=completed
  W->>DB: baseline set? build RegressionReport
  U->>A: GET /api/experiments/{id} (poll)
  A-->>U: metrics, progress, source label
```

## Deployment topology

```mermaid
flowchart TB
  subgraph compose["docker compose"]
    postgres["postgres:17.12"]
    redis["redis:7.4.12"]
    backend["backend :8000"]
    worker["worker (celery)"]
    frontend["frontend :3000"]
    otel["otel-collector :4317/:4318"]
    prom["prometheus :9090"]
  end
  frontend -- "AGENTLENS_API_URL" --> backend
  backend --> postgres
  backend --> redis
  worker --> postgres
  worker --> redis
  otel -- "OTLP/JSON" --> backend
  prom -- scrape --> otel
  backend -. "depends_on: healthy" .-> postgres
```

Health: backend `GET /readyz` (checks DB), worker `celery inspect ping`, frontend `GET /healthz`, Postgres `pg_isready`, Redis `redis-cli ping`. Compose `depends_on: service_healthy` orders start-up.

## Frontend structure

```
frontend/src/
  app/            routes (thin server wrappers) + route handlers (proxy, status, healthz)
  views/          client views: Dashboard, Datasets, Experiments, Comparison, Traces, Regression center, Alerts
  components/     AppShell, ui primitives (Loading/Empty/Error states), SourceBadge, Waterfall, MetricsTable
  lib/            api client, types (wire contract), formatting, span tree/waterfall maths, useResource hook
  test/           fetch mocking and fixtures
```

## Status and known gaps

Verified (real output, this repository):

* Backend: pytest suite (metrics, datasets, immutability triggers, auth/tenancy, experiments, regression, traces, privacy, dashboard, alerts, AgentFlow adapter, Celery wiring, seed, demo), ruff and mypy clean.
* Frontend: `tsc --noEmit`, ESLint, Vitest and `next build` pass. The production build was served (`next start`) against a live backend and the same-origin proxy returned live dashboard data. **Not done:** an interactive browser pass (the automation browser used here blocks localhost), so visual layout/responsiveness is only covered by component tests.
* End-to-end demo over HTTP (SQLite, in-process execution): seed → baseline → degraded candidate → regression → failing-trace lookup, see [DEMO](DEMO.md#verified-run).

Not verified / not built (do not rely on these):

* **Docker Compose, the Postgres path and real Celery+Redis were not executed** (Docker daemon unavailable in the authoring environment). `docker compose config` validates. The Celery task and queue settings are tested with `task_always_eager` and with an unreachable broker (HTTP 503 `queue_unavailable`), not against a live Redis. The model layer is portable SQLAlchemy 2 with PostgreSQL triggers for immutability, but only SQLite was run.
* **No migrations:** schema is created with `create_all()` at start-up. Alembic is future work.
* **AgentFlow:** no AgentFlow API/spec was available. `AgentFlowAdapter` + `map_agentflow_run` implement an *assumed* contract (`POST {base}/runs`, see [OBSERVABILITY](OBSERVABILITY.md)) and are tested only against an in-repo stub.
* **No LLM judge, embeddings or OpenAI/Azure adapters.** All metrics are deterministic; `lexical_cosine` is token-overlap, not semantic similarity. Hallucination detection is lexical/numeric claim-vs-evidence matching, not a factuality oracle. Judge calibration, pairwise comparison and human review are not built.
* Alerts are evaluated when `POST /api/alerts/evaluate` is called (no scheduler); notifications are in-app events plus an optional webhook. There is no notification-centre UI beyond the Alerts page, and no audit-event API (events are written to `audit_events` only).
* Statistics: a paired z-test (normal approximation) on per-case differences, gated by `min_samples`. No bootstrap or exact tests.
* No Prometheus `/metrics` endpoint on the backend; self-telemetry export from the API/worker is not implemented. Only the Collector pipeline config exists.
* Experiment traces are synthesised from adapter steps with deterministic ids (simulated timings), not captured by an OpenTelemetry SDK; external traces arrive via OTLP/JSON ingest. API keys are stored hashed but there is no key-management UI/endpoint, user table or RBAC (tenant = organization + API key).
* Retention is a function (`purge_expired`) not wired to a scheduler.
* UI scope vs the brief: Dashboard, Datasets (+versions/cases), Experiments, Comparison, Traces (waterfall/tree), Regressions, Alerts are present. There is no Applications page, no dataset editing/import form, no React Flow topology and no human-review controls.
