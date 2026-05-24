# Contributing

Thanks for being here. This is a small v0.1 project; the goal of these
notes is to make it easy to submit a change that has a chance of
landing.

## Local setup

You need Python 3.12+ and [`uv`](https://github.com/astral-sh/uv).

```bash
git clone https://github.com/matt-rachlin/agent-eval-harness
cd agent-eval-harness
uv sync                    # creates .venv with all dev deps
uv run aeh version         # sanity check
```

For the web UI:

```bash
cd web
pnpm install
pnpm dev                   # http://localhost:5173
```

## Running tests

The same matrix CI uses:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src/
uv run pytest tests/ --cov=src/agent_eval_harness --cov-report=term-missing
```

Coverage gate is 80% per module. New code should land with tests.

For the benchmarks:

```bash
uv run python -m benchmarks.run_all
```

## What's in scope for v0.1

- Bug fixes anywhere.
- Documentation improvements anywhere.
- New evaluator examples in `docs/evals-cookbook.md` or `demo/evals.py`.
- New built-in evaluators under `src/agent_eval_harness/engine/builtin/`.
- Adapter implementations under `engine/judges.py`.
- Web UI polish and accessibility fixes.

Out of scope until v0.2 (open an issue first, please):

- Storage backends other than DuckDB.
- Authentication and multi-tenant features.
- gRPC OTLP receiver.
- Anything that changes the public Python API in
  `src/agent_eval_harness/__init__.py` or the `@evaluator` decorator
  signature.

## Commit format

We use [Conventional Commits](https://www.conventionalcommits.org/):

```
feat(engine): support per-evaluator timeouts
fix(api): return 404 for unknown trace_id instead of 500
docs(cookbook): add retry-loop example
chore(deps): bump duckdb to 1.2
```

Types we use: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`,
`perf`, `build`, `ci`.

Squash-merge is the default. Keep the squashed commit message
conventional.

## Pull requests

- Open against `main`.
- One logical change per PR. Smaller is better.
- CI must be green (`ruff`, `mypy`, `pytest`, Docker build, `pnpm`
  typecheck and lint).
- If your change is user-visible, update the relevant `docs/*.md` page
  and add a line to the `[Unreleased]` section of `CHANGELOG.md`.

## Filing issues

[GitHub issues](https://github.com/matt-rachlin/agent-eval-harness/issues)
for bugs, feature requests, and questions. Include the harness version
(`aeh version`), Python version, and what you tried.

Security vulnerabilities follow a separate process — see
[SECURITY.md](SECURITY.md).
