# Deployment

`agent-eval-harness` ships as one container image. The intended
operational story is "run it on a single VM behind a reverse proxy,
mount a volume for the DuckDB file, point your agent at it." This
document covers how to do that and what to plan for.

## Docker Compose

The repository ships a `docker-compose.yml` that brings up two
services:

| Service | Purpose | Port |
|---|---|---|
| `aeh`   | Python process: collector + REST API. | `8000` (API + OTLP), `4318` (alias, same handler) |
| `web`   | nginx serving the prebuilt React UI.   | `3000` |

To run it:

```bash
docker compose up -d
```

That mounts `./data` into the container at `/data`, so the DuckDB file
persists across restarts at `./data/aeh.duckdb`.

```bash
# Health
curl http://localhost:8000/healthz
curl http://localhost:8000/readyz

# Send a trace
curl -X POST http://localhost:8000/v1/traces \
  -H 'Content-Type: application/json' -d @your-otlp.json

# Open the UI
open http://localhost:3000
```

## Environment variables

The harness reads a small, deliberate set of env vars. Everything else
that needs tuning is a CLI flag.

| Variable | Default | Effect |
|---|---|---|
| `AEH_DB_PATH`         | `/data/aeh.duckdb` (in the container), `aeh.duckdb` (CLI) | Path to the DuckDB file. Use `:memory:` for an ephemeral test instance. |
| `AEH_CORS_ALLOW_ALL`  | unset                | If `"1"`, allow all origins. Default is `localhost:3000` and `localhost:5173` only. Set this only if your UI runs on a different host. |
| `AEH_WEB_ROOT`        | `/srv/web` (container) | Directory of prebuilt UI assets. Only relevant for `aeh ui`. |
| `AEH_SERVE_DB`        | `aeh.duckdb`         | Used by the uvicorn factory when `aeh serve --reload` is in use. You will normally set this through `--db`. |
| `AEH_SERVE_EVALS`     | `evals`              | Same idea, but for the evaluators directory. Usually set via `--evals`. |

## CLI flags

`aeh serve` accepts:

```bash
aeh serve \
  --port 8000 \
  --host 0.0.0.0 \
  --db /data/aeh.duckdb \
  --evals /app/evals \
  [--reload]
```

`--reload` is for development only — it makes `uvicorn` reimport on
source changes. Do not use it in production.

## Sizing

DuckDB on a single Python process can sustain several hundred OTLP
requests per second (each containing a handful of spans) on a modern
laptop. See `benchmarks/RESULTS.md` for current numbers and the
methodology behind them.

If you need more throughput than one process can produce:

- Run multiple harness processes, each writing to its own DuckDB file
  per agent. Federate at query time if you need cross-agent views.
- Wait for Postgres support in v0.2.

Storage grows roughly linearly with span count. With small attribute
bags, expect ~250 bytes per span on disk; with heavy attributes
(stringified prompts, tool outputs in attributes), it can climb to
multiple KiB per span. Storing prompts and outputs in span attributes
is fine if you want them visible to evaluators; just budget for the
disk.

## Backups

The DuckDB file is the entire database. Snapshot it on whatever cadence
matches your loss tolerance:

```bash
# Cheap, atomic if the harness is paused or idle:
cp /data/aeh.duckdb /backups/aeh-$(date +%Y%m%d).duckdb

# Or use DuckDB's own EXPORT command for a portable dump:
duckdb /data/aeh.duckdb "EXPORT DATABASE '/backups/aeh-export' (FORMAT PARQUET);"
```

`EXPORT DATABASE` is safe to run against a live database — it takes a
read snapshot.

## Logging

The API process emits one JSON line per request to stdout. Capture it
with your container runtime's log driver:

```json
{"ts":"2026-05-24T16:33:36","level":"INFO","logger":"agent_eval_harness.api","msg":"request","method":"POST","path":"/v1/traces","status_code":200,"latency_ms":9.1}
```

Eval engine logs go to the same stream at the same level. Set
`PYTHONUNBUFFERED=1` (it is set in the Dockerfile already) so logs
appear in real time.

## Known limitations in v0.1

These are real and you should know about them before you deploy.

### Single-writer DuckDB

The store uses a single asyncio write lock around all writes (`spans`,
`traces`, `eval_results`). One process per database is the only
supported deployment. Multiple processes pointed at the same DuckDB
file will corrupt it. Postgres support (v0.2) lifts this restriction.

### Online runner state is in-memory

The trace stream that drives the online runner is an `asyncio.Queue`
inside the same process. If the process crashes between a span insert
and the evaluator dispatch, that trace's evaluators will not run until
someone triggers an offline replay over the affected window. The
ingested trace itself is safe — it's already in DuckDB.

### Replay jobs are in-memory

`POST /v1/replay` returns a job id you can poll, but the job registry
is process-local. If the process restarts, in-flight jobs are lost and
the job ids stop resolving. Re-trigger the replay against the same
window from the CLI to recover.

### No auth

There is no authentication on any endpoint, including `POST /v1/traces`.
Run the harness behind a reverse proxy (nginx, Caddy, Traefik) that
enforces mTLS, an internal IP allowlist, or basic auth. Don't put it on
the public internet.

### No gRPC OTLP

Only HTTP/JSON OTLP is supported in v0.1. Configure your agent's OTel
exporter accordingly:

```python
# Python
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

exporter = OTLPSpanExporter(endpoint="http://aeh-host:8000/v1/traces")
```

### CORS

The default CORS policy allows only `localhost:3000` and `localhost:5173`.
If your UI runs anywhere else, set `AEH_CORS_ALLOW_ALL=1`. That is fine
for an internal-network deployment but obviously not for anything that
faces real users — protect the API at the proxy layer instead.

### Storage migrations

There is only one migration today (`storage/migrations/001_initial.sql`),
applied on every boot. There is no online migration tooling in v0.1.
When v0.2 ships a Postgres backend, expect a documented one-shot
migration script.

## Upgrading

Within `0.1.x`, patch releases are backwards compatible. To upgrade,
rebuild or repull the image and `docker compose up -d`. Cross-minor
upgrades (`0.1` → `0.2`) will ship a migration note in the changelog.
