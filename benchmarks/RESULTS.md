# Benchmarks

Run on: 2026-05-24 20:45 UTC

Host: 12th Gen Intel(R) Core(TM) i9-12900K, 62 GB RAM (m-box)

Python: 3.13.12 (Linux-6.18.12-200.fc43.x86_64-x86_64-with-glibc2.42)

Methodology: all benchmarks use the in-process FastAPI TestClient and an in-memory or temp-file DuckDB store. No network involved. Numbers will be very different on a hosted VM vs a laptop; treat them as order-of-magnitude.

Reproduce with `uv run python -m benchmarks.run_all`.

## Summary

| Benchmark | Metric | Detail |
|---|---|---|
| Ingest (10,000 requests, 5 spans each) | 102 req/s, 510 spans/s | 98.05 s total |
| Ingest (2,000 requests, 50 spans each) | 15 req/s, 757 spans/s | 132.14 s total |
| Eval latency overall (n=5000) | p50 1.04 ms, p95 1.25 ms, p99 1.39 ms | mean 1.069 ms |
| Eval `bench_arithmetic` | p50 1.04 ms, p95 1.25 ms, p99 1.35 ms | mean 1.066 ms |
| Eval `bench_attribute_scan` | p50 1.04 ms, p95 1.25 ms, p99 1.39 ms | mean 1.071 ms |
| Eval `bench_constant` | p50 1.04 ms, p95 1.26 ms, p99 1.45 ms | mean 1.071 ms |
| Eval `bench_span_filter` | p50 1.04 ms, p95 1.25 ms, p99 1.42 ms | mean 1.073 ms |
| Eval `bench_status_agg` | p50 1.04 ms, p95 1.24 ms, p99 1.37 ms | mean 1.065 ms |
| Storage (10k spans, padding=8 B) | 263.4 bytes/span | 2572.0 KiB file |
| Storage (10k spans, padding=64 B) | 263.4 bytes/span | 2572.0 KiB file |
| Storage (10k spans, padding=512 B) | 263.4 bytes/span | 2572.0 KiB file |
