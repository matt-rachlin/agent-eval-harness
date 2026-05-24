# agent-eval-harness

> Open-source, self-hostable, OpenTelemetry-native eval harness that runs **online evals on live agent traces**.

<!-- This README is a stub. Component H will produce the final version with benchmarks, demo gif, install, and architecture diagram. -->

## Status

In active development. See `SPEC.md` for the architecture and component contracts.

## Quick start (preview — not yet wired)

```bash
docker compose up
# Point your agent's OTLP exporter at http://localhost:4318
# Visit http://localhost:3000 for the web UI
```

## License

[MIT](./LICENSE)
