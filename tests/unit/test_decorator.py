from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from agent_eval_harness.engine.decorator import (
    EvalReturn,
    clear_registry,
    evaluator,
    get_registry,
    load_evaluators_from,
)
from agent_eval_harness.schema import Trace


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_registry()
    yield
    clear_registry()


def _empty_trace(trace_id: str = "t" * 32) -> Trace:
    return Trace(
        trace_id=trace_id,
        spans=[],
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=1000.0,
        span_count=0,
    )


def test_evalreturn_scored_helper_sets_fields() -> None:
    r = EvalReturn.scored(0.7, reasoning="ok", n=3)
    assert r.score == 0.7
    assert r.reasoning == "ok"
    assert r.metadata == {"n": 3}
    assert not r.skipped


def test_evalreturn_skip_marks_skipped() -> None:
    r = EvalReturn.skip("no tool spans")
    assert r.skipped
    assert r.skip_reason == "no tool spans"
    assert r.score is None


def test_evalreturn_passed_failed_shortcuts() -> None:
    assert EvalReturn.passed_().score == 1.0
    assert EvalReturn.passed_().passed is True
    assert EvalReturn.failed().score == 0.0
    assert EvalReturn.failed().passed is False


def test_decorator_registers_function() -> None:
    @evaluator(name="my_eval", version="0.1")
    def my_eval(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    reg = get_registry()
    assert "my_eval" in reg
    entry = reg["my_eval"]
    assert entry.definition.version == "0.1"
    assert entry.definition.trigger == "on_trace"
    assert not entry.is_async
    assert not entry.wants_judge


def test_decorator_async_eval_marked_async() -> None:
    @evaluator(name="a_eval", version="0.1")
    async def a_eval(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    assert get_registry()["a_eval"].is_async


def test_decorator_judge_arg_recorded() -> None:
    @evaluator(name="j_eval", version="0.1", llm_judge=True, judge_model="claude-sonnet-4-6")
    def j_eval(trace: Trace, judge: object) -> EvalReturn:
        return EvalReturn.passed_()

    entry = get_registry()["j_eval"]
    assert entry.wants_judge
    assert entry.definition.llm_judge


def test_decorator_rejects_bad_threshold() -> None:
    with pytest.raises(ValueError, match="threshold"):

        @evaluator(name="bad", version="0.1", threshold=1.5)
        def bad(trace: Trace) -> EvalReturn:
            return EvalReturn.passed_()


def test_decorator_rejects_llm_judge_without_model() -> None:
    with pytest.raises(ValueError, match="judge_model"):

        @evaluator(name="bad", version="0.1", llm_judge=True)
        def bad(trace: Trace) -> EvalReturn:
            return EvalReturn.passed_()


def test_decorator_rejects_zero_arg_function() -> None:
    with pytest.raises(TypeError):

        @evaluator(name="noarg", version="0.1")
        def noarg() -> EvalReturn:  # type: ignore[misc]
            return EvalReturn.passed_()


def test_load_evaluators_from_directory(tmp_path: Path) -> None:
    pkg = tmp_path / "evals"
    pkg.mkdir()
    (pkg / "my_eval.py").write_text(
        "from agent_eval_harness.engine.decorator import evaluator, EvalReturn\n"
        "from agent_eval_harness.schema import Trace\n"
        "\n"
        "@evaluator(name='loaded_eval', version='1.0')\n"
        "def loaded_eval(trace: Trace) -> EvalReturn:\n"
        "    return EvalReturn.passed_()\n"
    )
    names = load_evaluators_from(pkg)
    assert names == ["loaded_eval"]
    assert "loaded_eval" in get_registry()


def test_load_evaluators_missing_path(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_evaluators_from(tmp_path / "nope")


def test_load_evaluators_single_file(tmp_path: Path) -> None:
    file = tmp_path / "single.py"
    file.write_text(
        "from agent_eval_harness.engine.decorator import evaluator, EvalReturn\n"
        "from agent_eval_harness.schema import Trace\n"
        "\n"
        "@evaluator(name='one', version='1.0')\n"
        "def one(trace: Trace) -> EvalReturn:\n"
        "    return EvalReturn.passed_()\n"
    )
    names = load_evaluators_from(file)
    assert names == ["one"]
