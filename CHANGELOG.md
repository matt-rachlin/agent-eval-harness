# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- Regression detection discovered evaluator names from the wall clock instead of the
  `now` it was given, so a run over historical data found none. It now uses `now`.

### Changed

- Security reports go through GitHub private vulnerability reporting, not email.

## [0.1.0] — 2026-05-24

Initial release.

### Added
- OTLP HTTP trace collector (FastAPI-based)
- DuckDB-backed trace and span storage with denormalized AEH attributes
- Eval engine with `@evaluator` decorator API, supporting deterministic and LLM-as-judge evaluators
- Online eval execution (streaming) and offline replay
- LLM-as-judge adapters for Anthropic, OpenAI, and Ollama
- REST API for traces, spans, runs, evals, and regression alerts (OpenAPI 3.1)
- React + Vite web UI with trace browser, eval views, and regression dashboard
- `aeh` CLI: `init`, `serve`, `ui`, `replay`, `report`, `evals`, `demo`
- Demo agent with planted regression and matching eval suite
- Welch's t-test–based regression detection (7d current vs 7d baseline)
- Docker image and `docker compose up` deployment
- GitHub Actions CI: lint (ruff), type-check (mypy), test (pytest, 80%+ coverage), Docker build
- Benchmarks: ingest throughput, eval latency, storage size
