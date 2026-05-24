"""``aeh ui`` — serve the prebuilt web bundle."""

from __future__ import annotations

import json
import os
from pathlib import Path

import typer
import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from agent_eval_harness.cli._io import console, err_console

_DEFAULT_DIST = Path("web/dist")
_FACTORY_ENV_DIST = "AEH_UI_DIST"
_FACTORY_ENV_API_BASE = "AEH_UI_API_BASE"


def _build_app() -> FastAPI:
    dist = Path(os.environ.get(_FACTORY_ENV_DIST, str(_DEFAULT_DIST))).resolve()
    api_base = os.environ.get(_FACTORY_ENV_API_BASE, "http://localhost:8000")

    if not dist.exists():
        raise FileNotFoundError(
            f"web bundle not found at {dist}. run `pnpm build` in web/ first, or `make web`."
        )

    # Write runtime-config.json so the SPA can pick up the api base at boot.
    # NOTE for Component D: web/src must fetch /runtime-config.json on startup
    # to honor this; until that lands, this file is informational only.
    (dist / "runtime-config.json").write_text(json.dumps({"apiBase": api_base}, indent=2) + "\n")

    app = FastAPI(title="agent-eval-harness UI")
    app.mount("/", StaticFiles(directory=str(dist), html=True), name="static")
    return app


_PORT_OPT = typer.Option(3000, "--port", "-p", help="TCP port to bind.")
_HOST_OPT = typer.Option("0.0.0.0", "--host", help="Interface to bind.")  # noqa: S104
_API_BASE_OPT = typer.Option(
    "http://localhost:8000",
    "--api-base",
    help="REST API base URL written into runtime-config.json.",
)
_DIST_OPT = typer.Option(
    _DEFAULT_DIST,
    "--dist",
    help="Path to the built web bundle.",
)


def run(
    port: int = _PORT_OPT,
    host: str = _HOST_OPT,
    api_base: str = _API_BASE_OPT,
    dist_dir: Path = _DIST_OPT,
) -> None:
    """Serve the prebuilt React bundle on PORT."""
    dist = dist_dir.resolve()
    if not dist.exists():
        err_console.print(
            f"[red]web bundle not found:[/red] {dist}\n"
            "run [bold]pnpm build[/bold] in web/ first, or [bold]make web[/bold]."
        )
        raise typer.Exit(code=1)

    os.environ[_FACTORY_ENV_DIST] = str(dist)
    os.environ[_FACTORY_ENV_API_BASE] = api_base
    console.print(f"serving UI from [cyan]{dist}[/cyan] on [bold]{host}:{port}[/bold]")
    uvicorn.run(
        "agent_eval_harness.cli.commands.ui:_build_app",
        factory=True,
        host=host,
        port=port,
        log_level="info",
    )


__all__ = ["run"]
