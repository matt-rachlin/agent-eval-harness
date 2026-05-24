"""Application factory for the agent-eval-harness REST API."""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agent_eval_harness._version import __version__
from agent_eval_harness.storage.base import TraceStore

from .dependencies import ReplayJob
from .routes import evals, regressions, runs, traces

_LOGGER_NAME = "agent_eval_harness.api"


_DESCRIPTION = (
    "Open-source, OpenTelemetry-native eval harness for agents. "
    "This REST API serves traces, runs, evaluator results, regression alerts, "
    "and triggers offline replay jobs. The web UI consumes the OpenAPI schema."
)

_DEV_ORIGINS = ["http://localhost:3000", "http://localhost:5173"]


class _JsonFormatter(logging.Formatter):
    """Single-line JSON log formatter for the API."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for attr in ("method", "path", "status_code", "latency_ms", "request_id"):
            v = record.__dict__.get(attr)
            if v is not None:
                payload[attr] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _configure_logging() -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def _error_response(
    status_code: int, code: str, message: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details or {}}}
    return JSONResponse(status_code=status_code, content=body)


def create_app(store: TraceStore, runner: Any | None = None) -> FastAPI:
    """Construct the unified collector + read-API FastAPI app.

    The collector POST /v1/traces endpoint is re-registered here so a single
    process serves both ingest and the read API, matching the spec's
    "unified API server" requirement.
    """
    logger = _configure_logging()

    app = FastAPI(
        title="agent-eval-harness",
        description=_DESCRIPTION,
        version=__version__,
        openapi_tags=[
            {"name": "traces", "description": "Trace ingest and read endpoints."},
            {"name": "runs", "description": "Agent run summaries."},
            {"name": "evals", "description": "Evaluator registry, results, and timeseries."},
            {"name": "regressions", "description": "Regression detection and offline replay."},
            {"name": "system", "description": "Liveness, readiness, and metadata."},
        ],
    )

    # Bind shared state for dependency providers.
    app.state.store = store
    app.state.runner = runner
    replay_jobs: dict[UUID, ReplayJob] = {}
    app.state.replay_jobs = replay_jobs

    _install_cors(app)
    _install_middleware(app, logger)
    _install_error_handlers(app)

    # System endpoints.
    @app.get(
        "/healthz",
        tags=["system"],
        summary="Liveness probe",
        description='Always returns {"status": "ok"} when the process is alive.',
    )
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(
        "/readyz",
        tags=["system"],
        summary="Readiness probe",
        description="Verifies the configured TraceStore is reachable.",
    )
    async def readyz() -> dict[str, str]:
        try:
            await store.list_traces(limit=1)
        except Exception as e:
            logger.exception("readyz storage check failed")
            raise HTTPException(status_code=503, detail=f"storage unreachable: {e}") from e
        return {"status": "ok"}

    # Mount route groups.
    app.include_router(traces.router)
    app.include_router(runs.router)
    app.include_router(evals.router)
    app.include_router(regressions.router)

    return app


def _install_cors(app: FastAPI) -> None:
    allow_all = os.environ.get("AEH_CORS_ALLOW_ALL") == "1"
    if allow_all:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    else:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=_DEV_ORIGINS,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )


def _install_middleware(app: FastAPI, logger: logging.Logger) -> None:
    @app.middleware("http")
    async def _log_requests(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            latency_ms = (time.perf_counter() - start) * 1000
            logger.exception(
                "unhandled exception in request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "latency_ms": round(latency_ms, 2),
                },
            )
            raise
        latency_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "latency_ms": round(latency_ms, 2),
            },
        )
        return response


def _install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        code = _code_for_status(exc.status_code)
        return _error_response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "validation_error",
            "request validation failed",
            details={"errors": exc.errors()},
        )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            f"{type(exc).__name__}: {exc}",
        )


def _code_for_status(status_code: int) -> str:
    mapping: dict[int, str] = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        422: "validation_error",
        429: "rate_limited",
        500: "internal_error",
        503: "service_unavailable",
    }
    return mapping.get(status_code, "error")
