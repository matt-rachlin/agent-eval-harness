"""Seed historical traces so the regression dashboard has data to surface.

Generates ``--count`` traces spread over ``--days`` days using calculator v1.0,
then ``--regression-count`` recent traces using v2.0 (the buggy version). The
combined timeseries shows a sharp drop in ``calculator_correctness`` at the
v2 deploy.
"""

from __future__ import annotations

import argparse
import random
import sys
import time

import httpx

from demo import agent as agent_mod
from demo import tools
from demo.scenarios import SCENARIOS

DEFAULT_BASE_URL = "http://localhost:8000"


def _backdate_spans(spans: list[agent_mod.SpanRecord], target_ns: int) -> None:
    """Shift all spans so the root's start_unix_nano == target_ns."""
    if not spans:
        return
    root_start = min(s.start_unix_nano for s in spans)
    delta = target_ns - root_start
    for s in spans:
        s.start_unix_nano += delta
        s.end_unix_nano += delta


def _make_trace(question: str, calc_version: str, when_ns: int) -> agent_mod.AgentResult:
    """Run the agent under a specific calculator version, backdated to ``when_ns``."""
    original = tools.CALCULATOR_VERSION
    tools.CALCULATOR_VERSION = calc_version
    try:
        result = agent_mod.run_agent(question)
    finally:
        tools.CALCULATOR_VERSION = original
    _backdate_spans(result.spans, when_ns)
    return result


def seed(
    base_url: str,
    *,
    count: int,
    days: int,
    regression_count: int,
    regression_hours: float,
    rng_seed: int,
) -> tuple[int, int]:
    """Post historical + regression traces. Returns (ok_count, fail_count)."""
    rng = random.Random(rng_seed)  # noqa: S311 — demo seed data, not security-sensitive
    collector_url = base_url.rstrip("/") + "/v1/traces"
    now_ns = time.time_ns()
    one_day_ns = 86_400 * 1_000_000_000

    # v1 historical: ``count`` traces, uniformly across the past ``days``,
    # excluding the most recent ``regression_hours``.
    cutoff_ns = now_ns - int(regression_hours * 3600 * 1_000_000_000)
    earliest_ns = now_ns - days * one_day_ns

    historical_questions = [s.question for s in SCENARIOS]
    ok = 0
    fail = 0
    with httpx.Client(timeout=5.0) as client:
        for _ in range(count):
            q = rng.choice(historical_questions)
            when_ns = rng.randint(earliest_ns, cutoff_ns)
            result = _make_trace(q, "1.0", when_ns)
            try:
                agent_mod.emit_to_collector(result, collector_url=collector_url, client=client)
                ok += 1
            except httpx.HTTPError as e:
                print(f"WARN: post failed for v1 trace: {e}", file=sys.stderr)
                fail += 1

        # v2 regression window: pick scenarios with calc_expressions containing %
        # (the bug surface) plus a handful of others for noise.
        regression_questions = [
            s.question for s in SCENARIOS if s.calc_expression and "%" in s.calc_expression
        ]
        if not regression_questions:
            regression_questions = historical_questions
        all_recent_questions = regression_questions + historical_questions[:3]
        for i in range(regression_count):
            q = all_recent_questions[i % len(all_recent_questions)]
            when_ns = rng.randint(cutoff_ns, now_ns)
            result = _make_trace(q, "2.0", when_ns)
            try:
                agent_mod.emit_to_collector(result, collector_url=collector_url, client=client)
                ok += 1
            except httpx.HTTPError as e:
                print(f"WARN: post failed for v2 trace: {e}", file=sys.stderr)
                fail += 1

    return ok, fail


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m demo.seed_data",
        description="Seed historical and regression traces into a running AEH instance.",
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="Collector base URL (default: %(default)s; trailing /v1/traces is appended).",
    )
    parser.add_argument("--count", type=int, default=300, help="v1 historical trace count.")
    parser.add_argument("--days", type=int, default=7, help="Days back to spread v1 traces over.")
    parser.add_argument(
        "--regression-count",
        type=int,
        default=30,
        help="v2 (buggy) trace count in the recent window.",
    )
    parser.add_argument(
        "--regression-hours",
        type=float,
        default=2.0,
        help="How recent the regression window starts (hours from now).",
    )
    parser.add_argument("--seed", type=int, default=1729, help="RNG seed.")
    args = parser.parse_args(argv)

    print(
        f"Seeding {args.count} v1 traces over {args.days}d and "
        f"{args.regression_count} v2 traces in the last {args.regression_hours}h "
        f"-> {args.base_url}",
    )
    ok, fail = seed(
        args.base_url,
        count=args.count,
        days=args.days,
        regression_count=args.regression_count,
        regression_hours=args.regression_hours,
        rng_seed=args.seed,
    )
    print(f"done: {ok} posted, {fail} failed")
    return 0 if fail == 0 else 1


# Re-export for tests / introspection.
__all__ = ["main", "seed"]


def _entrypoint() -> None:  # pragma: no cover
    raise SystemExit(main())


if __name__ == "__main__":  # pragma: no cover
    _entrypoint()
