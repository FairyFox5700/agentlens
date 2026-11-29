# AgentLens

Evaluation, regression detection and observability for LLM, RAG and agent applications.

* **Evaluate** – immutable, content-hashed datasets; deterministic metrics (exact match, token F1, Recall@K, nDCG, hallucination, groundedness, tool selection, approval compliance, ...); every score carries its reasoning and evidence.
* **Compare** – baseline vs candidate with explicit thresholds, a paired significance test, minimum-sample guard and flipped-case lists.
* **Observe** – OpenTelemetry GenAI traces: waterfall, tree, root cause, linked back to the failing evaluation case.
* **Alert** – rules over persisted traces and experiments; in-app plus optional webhook.

> **Honesty rule.** The UI computes nothing on its own. Every number comes from a live backend endpoint, and every view says whether its data is `live`, `seeded_demo` or `mixed`. Missing values render as `—`/"Not configured", never as `0`.

## Repository layout

| Path | What |
| --- | --- |
| `backend/` | FastAPI + SQLAlchemy + Celery service, metric registry, tests (owned by the backend workstream) |
| `frontend/` | Next.js 16 / React 19 / Tailwind 4 / TypeScript UI with Vitest tests |
| `docker/` | Backend Dockerfile, pinned requirements, OTel Collector and Prometheus config |
| `docker-compose.yml` | Postgres, Redis, backend, worker, frontend, otel-collector, Prometheus |
| `diagrams/*.mmd` | Mermaid sources (also embedded in the docs) |
| `docs/` | Architecture, evaluation guide, metrics, API, data model, observability, security, demo |
| `scripts/` | `seed_demo.py` (HTTP-only demo seeding), `check_docs.py` (docs consistency check) |
| `.github/workflows/ci.yml` | Frontend, backend, docs and container-build checks |

## Quick start (Docker)

```bash
cp .env.example .env
python -c "import secrets;print('AGENTLENS_API_KEY=al_'+secrets.token_urlsafe(32))" >> .env   # or edit the empty line
docker compose up --build
```

| Service | URL |
| --- | --- |
| UI | http://localhost:3000 |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |
| OTLP ingest (collector) | `localhost:4317` gRPC, `localhost:4318` HTTP |

An empty database shows empty states (not fake numbers). Populate it with [the demo](docs/DEMO.md).

## Quick start (local development, no Docker)

```bash
# backend: SQLite + in-process execution, no Redis needed
cd backend && python -m venv .venv && . .venv/bin/activate
pip install -r ../docker/requirements.backend-dev.txt && pip install -e . --no-deps
export AGENTLENS_BOOTSTRAP_API_KEY=al_dev_key_change_me
uvicorn agentlens.main:create_app --factory --port 8000

# frontend (new terminal)
cd frontend && cp .env.example .env.local   # set AGENTLENS_API_KEY=al_dev_key_change_me
npm ci && npm run dev                       # http://localhost:3000
```

## Frontend configuration

| Variable (server-side only) | Default | Meaning |
| --- | --- | --- |
| `AGENTLENS_API_URL` | `http://localhost:8000` | Backend base URL |
| `AGENTLENS_API_KEY` | *(none)* | Tenant API key, attached by the Next.js proxy as `X-API-Key`. Never sent to the browser. If unset the UI shows a configuration error instead of data. |

## Verification commands

```bash
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
cd backend  && pytest
python scripts/check_docs.py
docker compose config -q
```

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Evaluation guide](docs/EVALUATION_GUIDE.md) · [Metrics](docs/METRICS.md) · [API](docs/API.md) · [Data model](docs/DATA_MODEL.md) · [Observability](docs/OBSERVABILITY.md) · [Security](docs/SECURITY.md) · [Demo](docs/DEMO.md)

## Known gaps

See "Status and known gaps" in [ARCHITECTURE](docs/ARCHITECTURE.md#status-and-known-gaps) for what is verified and what is not.
