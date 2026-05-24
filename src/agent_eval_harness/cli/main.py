"""Top-level Typer app for ``aeh``."""

from __future__ import annotations

import typer

from agent_eval_harness._version import __version__
from agent_eval_harness.cli._io import console
from agent_eval_harness.cli.commands import (
    demo,
    evals,
    init,
    replay,
    report,
    serve,
    ui,
)

app = typer.Typer(
    name="aeh",
    help=(
        "agent-eval-harness command line.\n\n"
        "Run a local server, replay evals over historical traces, scaffold a "
        "project, and inspect registered evaluators."
    ),
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)

app.command("init")(init.run)
app.command("serve")(serve.run)
app.command("ui")(ui.run)
app.command("replay")(replay.run)
app.command("report")(report.run)
app.command("demo")(demo.run)

evals_app = typer.Typer(
    name="evals",
    help="Inspect or register evaluators.",
    no_args_is_help=True,
)
evals_app.command("list")(evals.list_cmd)
evals_app.command("register")(evals.register_cmd)
app.add_typer(evals_app, name="evals")


@app.command("version")
def version() -> None:
    """Print the installed agent-eval-harness version."""
    console.print(__version__)


__all__ = ["app"]
