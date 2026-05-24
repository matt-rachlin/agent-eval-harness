"""``aeh report`` — summarize eval scores and active regressions."""

from __future__ import annotations

import asyncio
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

import typer
from rich.table import Table

from agent_eval_harness.cli._io import console, err_console, parse_duration_or_iso
from agent_eval_harness.engine import (
    detect_regressions,
    get_registry,
    load_evaluators_from,
)
from agent_eval_harness.engine.builtin import register_all
from agent_eval_harness.storage.duckdb_store import DuckDBStore


class Format(StrEnum):
    md = "md"
    json = "json"
    table = "table"


_SINCE_OPT = typer.Option(..., "--since", help="Duration (e.g. 7d) or ISO timestamp.")
_FMT_OPT = typer.Option(Format.md, "--format", "-f", help="Output format.")
_DB_OPT = typer.Option(Path("aeh.duckdb"), "--db", help="DuckDB path.")
_EVALS_OPT = typer.Option(
    Path("evals"),
    "--evals",
    help="Directory of user evaluator modules to load.",
)


def run(
    since: str = _SINCE_OPT,
    fmt: Format = _FMT_OPT,
    db: Path = _DB_OPT,
    evals_dir: Path = _EVALS_OPT,
) -> None:
    """Print mean scores per eval and any active regressions."""
    try:
        since_dt = parse_duration_or_iso(since)
    except ValueError as exc:
        err_console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    register_all()
    if evals_dir.exists():
        load_evaluators_from(evals_dir)

    payload = asyncio.run(_collect(db=db, since_dt=since_dt))

    if fmt is Format.json:
        console.print_json(data=payload)
        return
    if fmt is Format.table:
        _render_table(payload)
        return
    _render_markdown(payload, since=since)


async def _collect(*, db: Path, since_dt: datetime) -> dict[str, Any]:
    store = DuckDBStore(db)
    await store.init_schema()
    names = sorted(get_registry().keys())
    evals_summary: list[dict[str, Any]] = []
    for name in names:
        buckets = await store.aggregate_eval_scores(name, since=since_dt)
        total_n = sum(n for _, _, n in buckets)
        mean = None if total_n == 0 else sum(m * n for _, m, n in buckets) / total_n
        evals_summary.append(
            {
                "name": name,
                "n": total_n,
                "mean": mean,
                "buckets": [
                    {"bucket_start": ts.isoformat(), "mean": m, "n": n} for ts, m, n in buckets
                ],
            }
        )

    regressions = await detect_regressions(store)
    store.close()

    return {
        "since": since_dt.isoformat(),
        "evals": evals_summary,
        "regressions": [
            {
                "eval_name": r.eval_name,
                "baseline_mean": r.baseline_mean,
                "current_mean": r.current_mean,
                "delta_pct": r.delta_pct,
                "p_value": r.p_value,
                "n_baseline": r.n_baseline,
                "n_current": r.n_current,
                "is_significant": r.is_significant,
            }
            for r in regressions
        ],
    }


def _fmt_mean(value: float | None) -> str:
    return f"{value:.3f}" if value is not None else "-"


def _render_table(payload: dict[str, Any]) -> None:
    table = Table(title=f"evals since {payload['since']}")
    table.add_column("eval")
    table.add_column("n", justify="right")
    table.add_column("mean", justify="right")
    for row in payload["evals"]:
        table.add_row(row["name"], str(row["n"]), _fmt_mean(row["mean"]))
    console.print(table)

    if not payload["regressions"]:
        console.print("[green]no regressions[/green]")
        return
    reg = Table(title="regressions")
    reg.add_column("eval")
    reg.add_column("baseline", justify="right")
    reg.add_column("current", justify="right")
    reg.add_column("delta%", justify="right")
    reg.add_column("p", justify="right")
    reg.add_column("significant")
    for r in payload["regressions"]:
        reg.add_row(
            r["eval_name"],
            f"{r['baseline_mean']:.3f}",
            f"{r['current_mean']:.3f}",
            f"{r['delta_pct']:.2f}",
            f"{r['p_value']:.4f}",
            "yes" if r["is_significant"] else "no",
        )
    console.print(reg)


def _render_markdown(payload: dict[str, Any], *, since: str) -> None:
    lines = [f"# eval report (since {since})", "", "| eval | n | mean |", "| --- | ---: | ---: |"]
    for row in payload["evals"]:
        lines.append(f"| `{row['name']}` | {row['n']} | {_fmt_mean(row['mean'])} |")
    lines += ["", "## regressions", ""]
    if not payload["regressions"]:
        lines.append("_none detected_")
    else:
        lines.append("| eval | baseline | current | delta% | p | significant |")
        lines.append("| --- | ---: | ---: | ---: | ---: | :---: |")
        for r in payload["regressions"]:
            sig = "yes" if r["is_significant"] else "no"
            lines.append(
                f"| `{r['eval_name']}` | {r['baseline_mean']:.3f} | {r['current_mean']:.3f}"
                f" | {r['delta_pct']:.2f} | {r['p_value']:.4f} | {sig} |"
            )
    console.print("\n".join(lines))


__all__ = ["Format", "run"]
