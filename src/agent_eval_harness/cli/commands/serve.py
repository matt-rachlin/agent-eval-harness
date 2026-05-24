"""``aeh serve`` — run the FastAPI app with online eval runner attached."""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import typer
import uvicorn
from fastapi import FastAPI

from agent_eval_harness.api.app import create_app
from agent_eval_harness.cli._io import console, err_console
from agent_eval_harness.engine import load_evaluators_from
from agent_eval_harness.engine.builtin import register_all
from agent_eval_harness.engine.runner import EvalRunner
from agent_eval_harness.storage.duckdb_store import DuckDBStore

_FACTORY_ENV_DB = "AEH_SERVE_DB"
_FACTORY_ENV_EVALS = "AEH_SERVE_EVALS"


def _build_app() -> FastAPI:
    """Construct the FastAPI app with a runner lifespan.

    Reads paths from environment variables so the function is importable as a
    factory by ``uvicorn`` when ``--reload`` is used.
    """
    db_path = os.environ.get(_FACTORY_ENV_DB, "aeh.duckdb")
    evals_dir = os.environ.get(_FACTORY_ENV_EVALS, "evals")

    register_all()
    evals_path = Path(evals_dir)
    if evals_path.exists():
        loaded = load_evaluators_from(evals_path)
        if loaded:
            console.print(f"loaded {len(loaded)} evaluator(s) from {evals_path}")

    store = DuckDBStore(db_path)
    runner = EvalRunner(store)
    app = create_app(store, runner=runner)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await store.init_schema()
        task = asyncio.create_task(runner.run_online(), name="aeh-online-runner")
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
            store.close()

    app.router.lifespan_context = lifespan
    return app


_PORT_OPT = typer.Option(8000, "--port", "-p", help="TCP port to bind.")
_HOST_OPT = typer.Option("0.0.0.0", "--host", help="Interface to bind.")  # noqa: S104
_DB_OPT = typer.Option(
    Path("aeh.duckdb"),
    "--db",
    help="Path to the DuckDB file (use ':memory:' for ephemeral).",
)
_EVALS_OPT = typer.Option(
    Path("evals"),
    "--evals",
    help="Directory of user evaluator modules to auto-load.",
)
_RELOAD_OPT = typer.Option(False, "--reload", help="Restart on code changes.")


def run(
    port: int = _PORT_OPT,
    host: str = _HOST_OPT,
    db: Path = _DB_OPT,
    evals_dir: Path = _EVALS_OPT,
    reload: bool = _RELOAD_OPT,
) -> None:
    """Boot the FastAPI app and the online eval runner."""
    os.environ[_FACTORY_ENV_DB] = str(db)
    os.environ[_FACTORY_ENV_EVALS] = str(evals_dir)

    console.print(f"starting aeh server on [bold]{host}:{port}[/bold] (db=[cyan]{db}[/cyan])")
    try:
        uvicorn.run(
            "agent_eval_harness.cli.commands.serve:_build_app",
            factory=True,
            host=host,
            port=port,
            reload=reload,
            log_level="info",
        )
    except KeyboardInterrupt:  # pragma: no cover -- interactive only
        err_console.print("stopped")


__all__ = ["run"]
