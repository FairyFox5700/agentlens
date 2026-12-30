# AgentLens case study assets

A production case-study visual set for AgentLens: evaluation, observability, regression detection, and Azure deployment.

## 1. Production deployment

![AgentLens production deployment](agentlens-production-architecture.png)

The production baseline runs in Azure Container Apps in Sweden Central with:

- Next.js frontend
- FastAPI API
- Celery worker and Beat scheduler
- Azure PostgreSQL Flexible Server
- Azure Managed Redis for broker/results
- Azure Container Registry
- Azure Key Vault
- Azure Log Analytics

## 2. Evaluation pipeline

![AgentLens evaluation pipeline](agentlens-evaluation-architecture.png)

AgentLens pins an immutable dataset version and frozen application configuration, queues a Celery experiment, executes each case, persists deterministic metric evidence, stores trace linkage, and creates a baseline-versus-candidate regression report.

## 3. LinkedIn case-study results

![AgentLens case-study results](agentlens-case-results-architecture.png)

A verified synthetic demo run created:

- 3 datasets: LLM, RAG, agent workflows
- 6 experiments: baseline plus candidate for each application type
- 240 total cases
- 22 LLM pass-to-fail flips
- 23 RAG pass-to-fail flips
- 20 agent pass-to-fail flips
- 1 critical regression verdict for every application type

These figures validate AgentLens' regression and observability workflow. They are synthetic mock-application results, not model benchmarks.

## UI screenshot tour

[Browse 11 captured UI screens](screenshots/README.md), from the dashboard and immutable dataset versions to experiment details, regression comparisons, traces, and alert rules. The gallery distinguishes seeded synthetic demo data from live telemetry.

## Editable sources

- `specs.json` — declarative diagram source
- `*_architecture.svg` — editable vector outputs
- `*_architecture.png` — LinkedIn-ready raster outputs
- `*_architecture.drawio` — editable draw.io planes
- `architecture.drawio` — combined three-tab diagram
- `_archviz.py`, `_drawio.py`, `generate.py` — local renderer

## LinkedIn draft

**The demo looked good. The candidate was 40% less accurate. AgentLens exposed the regression before shipping.**

We deployed AgentLens to Azure as a real evaluation and observability stack:

- FastAPI API
- Next.js UI
- PostgreSQL for persisted evidence
- Redis-backed Celery worker and Beat
- Container Apps for API, frontend, worker, and scheduler
- Azure Container Registry, Key Vault, and Log Analytics

Then we ran 240 synthetic cases across three workflows:

- LLM: 22 pass-to-fail flips
- RAG: 23 pass-to-fail flips
- Agent: 20 pass-to-fail flips

The baseline used mock accuracy `1.0`; the candidate used `0.4`. AgentLens pinned the dataset version, ran each experiment, compared per-case results, and stored a regression report for every application type.

The important lesson: a success metric is not enough.

For AI products, teams need reproducible datasets, immutable application configurations, trace-linked failures, baseline comparisons, and scheduled alert evaluation. Otherwise, a demo can look healthy while quality quietly drops across real cases.

AgentLens is an open-source evaluation and observability project for LLM, RAG, and agent applications. It can run locally or on Azure, and it explicitly labels demo data separately from live data.

This run used deterministic mock applications. The numbers demonstrate the evaluation and regression workflow, not model quality benchmarks.

What quality signal would you want every AI release to pass before production?
