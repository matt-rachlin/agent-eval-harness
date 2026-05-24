"""``aeh evals list`` and ``aeh evals register`` subcommands."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.table import Table

from agent_eval_harness.cli._io import console, err_console
from agent_eval_harness.engine import get_registry, load_evaluators_from
from agent_eval_harness.engine.builtin import register_all

_LIST_EVALS_OPT = typer.Option(
    Path("evals"),
    "--evals",
    help="Directory of user evaluator modules to also load.",
)


def list_cmd(evals_dir: Path = _LIST_EVALS_OPT) -> None:
    """List every registered evaluator (built-ins + user)."""
    register_all()
    if evals_dir.exists():
        load_evaluators_from(evals_dir)

    registry = get_registry()
    if not registry:
        console.print("[yellow]no evaluators registered[/yellow]")
        return

    table = Table(title=f"registered evaluators ({len(registry)})")
    table.add_column("name")
    table.add_column("version")
    table.add_column("trigger")
    table.add_column("threshold", justify="right")
    table.add_column("llm_judge")
    table.add_column("module")
    for name in sorted(registry):
        entry = registry[name]
        d = entry.definition
        table.add_row(
            d.name,
            d.version,
            d.trigger,
            f"{d.threshold:.2f}",
            "yes" if d.llm_judge else "no",
            d.module_path,
        )
    console.print(table)


_REGISTER_PATH_ARG = typer.Argument(
    ...,
    help="File or directory containing @evaluator-decorated functions.",
    exists=True,
)


def register_cmd(path: Path = _REGISTER_PATH_ARG) -> None:
    """Register evaluators from PATH (one-shot; for servers use ``aeh serve``)."""
    try:
        added = load_evaluators_from(path)
    except Exception as exc:
        err_console.print(f"[red]error:[/red] {type(exc).__name__}: {exc}")
        raise typer.Exit(code=1) from exc

    if not added:
        console.print(f"loaded [cyan]{path}[/cyan] but no new evaluators were registered.")
        return

    table = Table(title=f"registered {len(added)} evaluator(s)")
    table.add_column("name")
    table.add_column("module")
    registry = get_registry()
    for name in added:
        entry = registry.get(name)
        table.add_row(name, entry.definition.module_path if entry else "?")
    console.print(table)


__all__ = ["list_cmd", "register_cmd"]
