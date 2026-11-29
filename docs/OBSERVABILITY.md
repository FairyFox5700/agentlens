# Observability

```mermaid
flowchart LR
  APP["Application / agent<br/>OTel GenAI semantic conventions"] -- "OTLP gRPC/HTTP" --> COL["otel-collector<br/>memory_limiter, batch"]
  COL -- "OTLP/JSON + X-API-Key" --> ING["POST /v1/traces"]
  ING --> RED["Privacy filter<br/>drop content, redact PII/secrets"]
  RED --> STORE[("traces + spans")]
  STORE --> TAPI["GET /api/traces, /api/traces/{id}"]
  TAPI --> WF["UI waterfall, tree, root cause"]
  STORE --> ALR["Alert evaluation<br/>trace_error_rate"]
  STORE --> DASH["GET /api/dashboard/summary"]
  COL -- "spanmetrics" --> PROM["Prometheus :9090"]
  RUN["Experiment executor"] -- "synthetic traces,<br/>source=seeded_demo|live" --> STORE
```

## Emitting telemetry

Instrument applications with OpenTelemetry GenAI semantic conventions and export OTLP to the collector (`localhost:4317` gRPC / `4318` HTTP). The collector batches and forwards to AgentLens as OTLP/JSON with `X-API-Key`.

Recognised attributes: `gen_ai.operation.name` (`chat`, `invoke_agent`, `execute_tool`, ...), `gen_ai.agent.name`, `gen_ai.tool.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens` / `output_tokens`, `error.type`; AgentLens extensions `agentlens.application_id`, `agentlens.workflow_id`, `agentlens.retry_count`, `agentlens.cost_usd`.

## Direct ingestion

```bash
curl -X POST http://localhost:8000/v1/traces/ingest -H "X-API-Key: $KEY" -H 'content-type: application/json' -d @otlp.json
```
Ingestion is idempotent, tolerates out-of-order and split batches and returns per-span rejections.

## What the UI shows

* **Traces list** – filter by status, application, agent, operation, minimum duration, trace id.
* **Trace detail** – waterfall and tree (toggle), span inspector (tokens, model, tool, retries, error type, events, redacted attributes), **root cause** (deepest failing tool span with the responsible agent; highlighted failure path) and, for experiment-produced traces, the linked evaluation case and failing metrics.
* Experiment results link to their traces and regression reports link baseline vs candidate traces.

## Prometheus

The collector's `spanmetrics` connector exposes request counts, errors and duration histograms (dimensions `gen_ai.operation.name`, `gen_ai.agent.name`) on `:8889`; Prometheus scrapes it and the collector's own metrics (`:8888`). **The AgentLens backend does not yet expose its own `/metrics`**; `docker/prometheus.yml` documents where to add it.

## Privacy

Content attributes (`gen_ai.prompt`, `gen_ai.completion`, `gen_ai.input.messages`, ...) are dropped unless `AGENTLENS_CAPTURE_CONTENT=true`; even then PII/secrets are redacted (emails, phones, card numbers, SSN, IPs, API keys, bearer tokens, JWTs, IBANs). See [SECURITY](SECURITY.md).

## Provenance

Experiment-produced traces of the mock applications are `seeded_demo`; ingested traces are `live`. The dashboard `data_source` reports `live`, `seeded_demo`, `mixed` or `empty`, and the UI labels every list and detail view accordingly.
