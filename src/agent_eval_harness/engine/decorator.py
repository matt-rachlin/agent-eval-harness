"""User-facing `@evaluator` decorator, `EvalReturn` return type, and registry."""

from __future__ import annotations

import importlib.util
import inspect
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from agent_eval_harness.schema import EvalDefinition, Trace

type Trigger = Literal["on_trace", "on_run", "manual"]


class EvalReturn(BaseModel):
    """User-facing return value from an evaluator function.

    The runner converts this into a persisted :class:`EvalResult`, filling in
    identifiers and timing. ``skipped=True`` returns are not persisted.
    """

    score: float | None = None
    passed: bool | None = None
    skipped: bool = False
    skip_reason: str | None = None
    reasoning: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def scored(
        cls,
        score: float,
        *,
        passed: bool | None = None,
        reasoning: str | None = None,
        **metadata: Any,
    ) -> EvalReturn:
        """Return an evaluated score in [0.0, 1.0]."""
        return cls(score=score, passed=passed, reasoning=reasoning, metadata=metadata)

    @classmethod
    def skip(cls, reason: str) -> EvalReturn:
        """Skip this evaluator for the current trace (no result is persisted)."""
        return cls(skipped=True, skip_reason=reason)

    @classmethod
    def passed_(cls, reasoning: str | None = None, **metadata: Any) -> EvalReturn:
        """Shortcut for ``score=1.0, passed=True``."""
        return cls(score=1.0, passed=True, reasoning=reasoning, metadata=metadata)

    @classmethod
    def failed(cls, reasoning: str | None = None, **metadata: Any) -> EvalReturn:
        """Shortcut for ``score=0.0, passed=False``."""
        return cls(score=0.0, passed=False, reasoning=reasoning, metadata=metadata)


type EvaluatorCallable = Callable[..., EvalReturn | Awaitable[EvalReturn]]


@dataclass
class RegisteredEvaluator:
    """Registry entry: evaluator metadata plus the wrapped callable."""

    definition: EvalDefinition
    func: EvaluatorCallable
    is_async: bool
    wants_judge: bool


_REGISTRY: dict[str, RegisteredEvaluator] = {}


def get_registry() -> dict[str, RegisteredEvaluator]:
    """Return the live registry mapping eval names to entries."""
    return _REGISTRY


def clear_registry() -> None:
    """Remove all registered evaluators (test helper)."""
    _REGISTRY.clear()


def evaluator(
    *,
    name: str,
    version: str,
    trigger: Trigger = "on_trace",
    threshold: float = 0.5,
    llm_judge: bool = False,
    judge_model: str | None = None,
    description: str = "",
) -> Callable[[EvaluatorCallable], EvaluatorCallable]:
    """Register a function as an evaluator under ``name``.

    The wrapped function must accept a :class:`Trace` and return an
    :class:`EvalReturn`. If ``llm_judge=True`` it may take a second positional
    argument ``judge`` which the runner injects.
    """

    if not (0.0 <= threshold <= 1.0):
        raise ValueError(f"threshold must be in [0, 1], got {threshold}")
    if llm_judge and judge_model is None:
        raise ValueError("judge_model is required when llm_judge=True")

    def decorator(func: EvaluatorCallable) -> EvaluatorCallable:
        sig = inspect.signature(func)
        params = list(sig.parameters.values())
        if not params:
            raise TypeError(f"evaluator {name!r} must accept at least a Trace argument")
        wants_judge = len(params) >= 2

        definition = EvalDefinition(
            name=name,
            version=version,
            description=description or (func.__doc__ or "").strip().split("\n")[0],
            trigger=trigger,
            threshold=threshold,
            llm_judge=llm_judge,
            module_path=f"{func.__module__}.{func.__name__}",
        )
        _REGISTRY[name] = RegisteredEvaluator(
            definition=definition,
            func=func,
            is_async=inspect.iscoroutinefunction(func),
            wants_judge=wants_judge and llm_judge,
        )
        return func

    return decorator


def load_evaluators_from(path: Path) -> list[str]:
    """Import every ``*.py`` file under ``path`` so its ``@evaluator``s register.

    Returns the list of newly-registered eval names. Files starting with ``_``
    are ignored. ``path`` may be a single file or a directory.
    """

    if not path.exists():
        raise FileNotFoundError(path)

    before = set(_REGISTRY)
    files = [path] if path.is_file() else sorted(p for p in path.rglob("*.py") if p.name[0] != "_")
    for file in files:
        _import_file(file)
    return sorted(set(_REGISTRY) - before)


def _import_file(file: Path) -> None:
    module_name = f"_aeh_user_evals_{file.stem}_{abs(hash(str(file.resolve())))}"
    spec = importlib.util.spec_from_file_location(module_name, file)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import evaluator file {file}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)


# Trace re-export so user evals can do ``from agent_eval_harness.engine import Trace``
# without reaching into the schema module.
__all__ = [
    "EvalReturn",
    "RegisteredEvaluator",
    "Trace",
    "clear_registry",
    "evaluator",
    "get_registry",
    "load_evaluators_from",
]
