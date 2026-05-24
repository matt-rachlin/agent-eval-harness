"""``aeh init`` — scaffold an evals directory and project config."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.panel import Panel

from agent_eval_harness.cli._io import console, err_console

_EXAMPLE_EVAL = '''"""Example evaluator. Edit or replace with your own."""

from agent_eval_harness import Trace
from agent_eval_harness.engine import EvalReturn, evaluator


@evaluator(
    name="example_trace_not_empty",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass when the trace has at least one span.",
)
def example_trace_not_empty(trace: Trace) -> EvalReturn:
    if not trace.spans:
        return EvalReturn.failed(reasoning="trace has no spans")
    return EvalReturn.passed_(reasoning=f"trace has {len(trace.spans)} spans")
'''

_AEH_TOML = """# agent-eval-harness configuration. Edit to taste.
[server]
port = 8000
db_path = "aeh.duckdb"

[cors]
# Comma-separated origins or "*" to allow all (dev only).
allow_origins = "http://localhost:3000,http://localhost:5173"

[evals]
# Directory scanned for @evaluator-decorated functions on `aeh serve`.
path = "evals"
"""

_GITIGNORE = """*.duckdb
.env
"""

_PATH_ARG = typer.Argument(
    Path("."),
    help="Project root to scaffold. Defaults to the current directory.",
    file_okay=False,
    dir_okay=True,
)
_FORCE_OPT = typer.Option(
    False,
    "--force",
    "-f",
    help="Overwrite existing files instead of refusing.",
)


def run(path: Path = _PATH_ARG, force: bool = _FORCE_OPT) -> None:
    """Create ``evals/example.py``, ``aeh.toml``, and ``.gitignore`` under PATH."""
    path = path.resolve()
    path.mkdir(parents=True, exist_ok=True)

    evals_dir = path / "evals"
    example = evals_dir / "example.py"
    aeh_toml = path / "aeh.toml"
    gitignore = path / ".gitignore"

    targets: list[tuple[Path, str]] = [
        (example, _EXAMPLE_EVAL),
        (aeh_toml, _AEH_TOML),
        (gitignore, _GITIGNORE),
    ]

    if not force:
        existing = [t for t, _ in targets if t.exists()]
        if existing:
            err_console.print(
                "[red]refusing to overwrite existing files:[/red] "
                + ", ".join(str(p.relative_to(path)) for p in existing),
            )
            err_console.print("re-run with [bold]--force[/bold] to replace them.")
            raise typer.Exit(code=1)

    evals_dir.mkdir(exist_ok=True)
    for target, content in targets:
        target.write_text(content)

    next_steps = (
        f"Wrote files into [bold]{path}[/bold]:\n"
        "  evals/example.py    sample evaluator\n"
        "  aeh.toml            server + cors config\n"
        "  .gitignore          ignore local duckdb and dotenv\n\n"
        "Next steps:\n"
        "  1. [bold]aeh serve[/bold]              start the API on :8000\n"
        "  2. point your agent's OTLP/HTTP exporter at it\n"
        "  3. [bold]aeh report --since 1h[/bold]  see the scores roll in"
    )
    console.print(Panel(next_steps, title="aeh init", border_style="cyan"))


__all__ = ["run"]
