"""``aeh replay`` — re-run evaluators against historical traces."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

import typer
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn

from agent_eval_harness.cli._io import console, err_console, parse_duration_or_iso
from agent_eval_harness.engine import (
    get_registry,
    load_evaluators_from,
)
from agent_eval_harness.engine.builtin import register_all
from agent_eval_harness.engine.runner import EvalRunner
from agent_eval_harness.storage.duckdb_store import DuckDBStore

_EVAL_OPT = typer.Option(..., "--eval", help="Evaluator name to replay.")
_SINCE_OPT = typer.Option(..., "--since", help="Duration (e.g. 7d) or ISO timestamp.")
_UNTIL_OPT = typer.Option(None, "--until", help="Upper bound (same format).")
_DB_OPT = typer.Option(Path("aeh.duckdb"), "--db", help="DuckDB path.")
_EVALS_OPT = typer.Option(
    Path("evals"),
    "--evals",
    help="Directory of user evaluator modules to load.",
)
_AGENT_OPT = typer.Option(None, "--agent", help="Restrict to one agent_name.")
_LIMIT_OPT = typer.Option(10_000, "--limit", help="Max traces to scan.")
_DRY_OPT = typer.Option(
    False,
    "--dry-run",
    help="Print what would be evaluated without persisting results.",
)


def run(
    eval_name: str = _EVAL_OPT,
    since: str = _SINCE_OPT,
    until: str | None = _UNTIL_OPT,
    db: Path = _DB_OPT,
    evals_dir: Path = _EVALS_OPT,
    agent_name: str | None = _AGENT_OPT,
    limit: int = _LIMIT_OPT,
    dry_run: bool = _DRY_OPT,
) -> None:
    """Replay an evaluator over the trace window [SINCE, UNTIL)."""
    try:
        since_dt = parse_duration_or_iso(since)
        until_dt = parse_duration_or_iso(until) if until else None
    except ValueError as exc:
        err_console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    register_all()
    if evals_dir.exists():
        load_evaluators_from(evals_dir)

    if eval_name not in get_registry():
        err_console.print(
            f"[red]error:[/red] evaluator {eval_name!r} is not registered. "
            f"Known: {sorted(get_registry())}"
        )
        raise typer.Exit(code=2)

    exit_code = asyncio.run(
        _run_replay(
            db=db,
            eval_name=eval_name,
            since_dt=since_dt,
            until_dt=until_dt,
            agent_name=agent_name,
            limit=limit,
            dry_run=dry_run,
        ),
    )
    raise typer.Exit(code=exit_code)


async def _run_replay(
    *,
    db: Path,
    eval_name: str,
    since_dt: datetime,
    until_dt: datetime | None,
    agent_name: str | None,
    limit: int,
    dry_run: bool,
) -> int:
    store = DuckDBStore(db)
    await store.init_schema()

    traces = await store.list_traces(
        agent_name=agent_name,
        since=since_dt,
        until=until_dt,
        limit=limit,
    )

    console.print(
        f"replaying [bold]{eval_name}[/bold] over [cyan]{len(traces)}[/cyan] trace(s)"
        + (" [yellow](dry-run)[/yellow]" if dry_run else "")
    )

    if dry_run:
        for trace in traces:
            console.print(
                f"  would evaluate {eval_name} on trace_id={trace.trace_id} "
                f"agent={trace.agent_name or '-'} spans={trace.span_count}"
            )
        store.close()
        return 0

    runner = EvalRunner(store)
    columns = (SpinnerColumn(), TextColumn("[bold blue]replay"), BarColumn(), MofNCompleteColumn())
    with Progress(*columns, console=console, transient=True) as progress:
        task_id = progress.add_task("replay", total=max(len(traces), 1))
        report = await runner.replay(
            since=since_dt,
            until=until_dt,
            eval_names=[eval_name],
            agent_name=agent_name,
            limit=limit,
        )
        progress.update(task_id, completed=len(traces))

    console.print(
        f"done: ran={report.n_evals_run} ok={report.n_results} "
        f"skipped={report.n_skipped} errors={report.n_errors}"
    )
    store.close()
    return 1 if report.n_errors > 0 else 0


__all__ = ["run"]
