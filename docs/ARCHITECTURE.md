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

* **Backend is still being built in parallel.** At the time this frontend was written the backend branch implemented health, auth/tenancy and datasets; experiments, regressions, traces, dashboard, alerts, seed data, Celery wiring and the privacy module are defined by the contract tests in `backend/tests/` only. The frontend types in `frontend/src/lib/types.ts` and the views follow those tests. **The UI has therefore been verified against mocked HTTP responses and the contract, not against a running full backend.** Re-run `docs/DEMO.md` end-to-end once the backend slices land.
* Fields/filters not evidenced by a contract test are marked *assumed* in [API.md](API.md#contract-status).
* The Docker images, `docker compose up` and the collector/Prometheus configs could not be executed in the authoring environment (Docker daemon unavailable). `docker compose config` validates; image builds are exercised in CI.
* The worker command targets `agentlens.worker.celery_app`, which `backend/tests/test_celery_config.py` requires but which did not exist yet.
* The backend has no Prometheus `/metrics` endpoint; Prometheus currently scrapes only collector-derived span metrics.
* Backend packaging: seed JSONL files must be shipped as package data for the Docker image to run the seed loader (check `backend/pyproject.toml` once `agentlens.seed` lands).
