# AgentLens UI screenshot tour

These screenshots were captured from the deployed AgentLens UI on December 30, 2026. They show the product across dashboard, data setup, experiment execution, regression analysis, traces, and alerting. The dashboard combines live telemetry and seeded demo data; the UI labels the source. Seeded demo measurements are synthetic and are not model benchmarks.

## Overview

| Screen | What it shows |
| --- | --- |
| [Dashboard](01-dashboard.png) | Persisted experiment and trace summaries, source disclosure, recent experiments and regressions |
| [Datasets](02-datasets.png) | Dataset types, sources, immutable version numbers, and case counts |
| [Experiments](04-experiments.png) | Completed baseline/candidate runs, dataset versions, and seeded/live labels |
| [Regression center](05-regressions.png) | Regression verdicts, severity, candidate/baseline links, and source |
| [Traces](06-traces.png) | OpenTelemetry trace list with status, latency, spans, tokens, and source |
| [Alerts](07-alerts.png) | Alert rule configuration and active events |

## Drill-down views

### RAG dataset version

![RAG dataset details and immutable version](09-rag-dataset.png)

### RAG candidate experiment

![RAG candidate experiment metrics and per-case results](10-rag-experiment.png)

### Baseline comparison

![RAG baseline versus candidate comparison](08-rag-comparison.png)

The comparison reports a critical regression with 23 pass-to-fail flips across 40 cases. This uses deterministic mock applications and synthetic cases, not a model benchmark.

### Trace detail

![Trace detail linked to its experiment case](11-trace-detail.png)

### Single-case regression report

![Regression report showing the sample-size guard for a one-case comparison](12-regression-detail.png)

This report is intentionally inconclusive: one evaluated case is below the configured minimum sample size. AgentLens does not claim statistical significance or regression from insufficient data.

## Production architecture

See the [Azure production architecture](../agentlens-production-architecture.png), [evaluation pipeline](../agentlens-evaluation-architecture.png), and [case-study results flow](../agentlens-case-results-architecture.png).
