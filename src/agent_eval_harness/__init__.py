"""agent-eval-harness: OpenTelemetry-native online eval harness for agents."""

from __future__ import annotations

from ._version import __version__
from .schema import (
    AgentRun,
    EvalDefinition,
    EvalResult,
    RegressionAlert,
    Span,
    Trace,
)
from .storage.base import TraceStore
from .storage.duckdb_store import DuckDBStore

__all__ = [
    "AgentRun",
    "DuckDBStore",
    "EvalDefinition",
    "EvalResult",
    "RegressionAlert",
    "Span",
    "Trace",
    "TraceStore",
    "__version__",
]
