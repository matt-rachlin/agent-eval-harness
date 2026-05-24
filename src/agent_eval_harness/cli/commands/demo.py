"""``aeh demo`` — print the four-step demo guide and (optionally) seed data."""

from __future__ import annotations

import subprocess
import sys

import typer
from rich.panel import Panel

from agent_eval_harness.cli._io import console, err_console

_DEMO_TEXT = """\
[bold]agent-eval-harness demo[/bold] (~30 seconds end to end)

  1. start the stack
     [cyan]docker compose up -d[/cyan]
     (collector :4318, api :8000, web :3000)

  2. seed 7 days of v1 history plus a recent v2 regression window
     [cyan]python -m demo.seed_data --base-url http://localhost:8000 --count 300 --days 7[/cyan]

  3. (optional) fire a fresh buggy run to watch the live eval trigger
     [cyan]DEMO_CALC_VERSION=2.0 python -m demo.agent --question "what is 10 % 3 plus 2"[/cyan]

  4. see the regression
     [cyan]open http://localhost:3000/regressions[/cyan]
     [cyan]curl http://localhost:8000/v1/evals/calculator_correctness/timeseries | jq[/cyan]

run with [bold]--run-seed[/bold] to execute step 2 against http://localhost:8000.
"""

_RUN_SEED_OPT = typer.Option(
    False,
    "--run-seed",
    help="Execute `python -m demo.seed_data` against http://localhost:8000.",
)
_BASE_URL_OPT = typer.Option(
    "http://localhost:8000",
    "--base-url",
    help="API base URL used when --run-seed is set.",
)


def run(run_seed: bool = _RUN_SEED_OPT, base_url: str = _BASE_URL_OPT) -> None:
    """Show the demo cheat-sheet (and optionally seed data)."""
    console.print(Panel(_DEMO_TEXT, title="aeh demo", border_style="cyan"))

    if not run_seed:
        return

    cmd = [
        sys.executable,
        "-m",
        "demo.seed_data",
        "--base-url",
        base_url,
        "--count",
        "300",
        "--days",
        "7",
    ]
    console.print(f"running: [cyan]{' '.join(cmd)}[/cyan]")
    try:
        result = subprocess.run(cmd, check=False)  # noqa: S603
    except FileNotFoundError as exc:
        err_console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    if result.returncode != 0:
        err_console.print(f"[red]seed exited with status {result.returncode}[/red]")
        raise typer.Exit(code=result.returncode)


__all__ = ["run"]
