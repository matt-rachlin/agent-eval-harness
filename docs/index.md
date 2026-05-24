# agent-eval-harness docs

`agent-eval-harness` (`aeh` on the command line) is an open-source eval
harness for LLM agents. It accepts OpenTelemetry traces over OTLP/HTTP,
runs Python evaluators against each trace as it arrives, and surfaces
regressions through a REST API and web UI.

## Where to start

- [Quickstart](quickstart.md) — install, run the demo, write your first
  evaluator. About ten minutes end-to-end.
- [Concepts](concepts.md) — traces, spans, agent runs, evaluators, judges,
  regression detection. Read this once and the rest of the docs make sense.
- [Architecture](architecture.md) — the diagram, the design decisions, and
  the trade-offs behind each one.

## Reference

- [Evaluator cookbook](evals-cookbook.md) — seven worked examples for
  common eval shapes, with notes on when each one is and is not the right
  tool.
- [REST API](api.md) — endpoint reference. The OpenAPI 3.1 schema at
  `/openapi.json` is the authoritative source; this page is the human
  summary.
- [Deployment](deployment.md) — Docker Compose, environment variables,
  backups, known limitations.

## Project links

- [README](../README.md)
- [CHANGELOG](../CHANGELOG.md)
- [Contributing](../CONTRIBUTING.md)
- [Security policy](../SECURITY.md)
- [License](../LICENSE)
