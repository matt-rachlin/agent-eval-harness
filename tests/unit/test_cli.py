"""Tests for the ``aeh`` command line."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agent_eval_harness._version import __version__
from agent_eval_harness.cli._io import parse_duration_or_iso
from agent_eval_harness.cli.main import app
from agent_eval_harness.engine.decorator import clear_registry

runner = CliRunner()


@pytest.fixture(autouse=True)
def _clean_registry() -> None:
    clear_registry()
    yield
    clear_registry()


# ---- _io.parse_duration_or_iso ------------------------------------------------


def test_parse_duration_shorthand() -> None:
    now = datetime(2026, 5, 24, 12, 0, tzinfo=UTC)
    assert parse_duration_or_iso("1h", now=now) == now - timedelta(hours=1)
    assert parse_duration_or_iso("24h", now=now) == now - timedelta(hours=24)
    assert parse_duration_or_iso("7d", now=now) == now - timedelta(days=7)
    assert parse_duration_or_iso("30m", now=now) == now - timedelta(minutes=30)
    assert parse_duration_or_iso("2w", now=now) == now - timedelta(days=14)


def test_parse_iso_with_z_suffix() -> None:
    parsed = parse_duration_or_iso("2026-05-20T00:00:00Z")
    assert parsed == datetime(2026, 5, 20, tzinfo=UTC)


def test_parse_iso_naive_treated_as_utc() -> None:
    parsed = parse_duration_or_iso("2026-05-20T00:00:00")
    assert parsed.tzinfo is UTC


def test_parse_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="invalid"):
        parse_duration_or_iso("not a real value")


# ---- top-level smoke ----------------------------------------------------------


def test_root_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "aeh" in result.stdout


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


@pytest.mark.parametrize(
    "args",
    [
        ["init", "--help"],
        ["serve", "--help"],
        ["ui", "--help"],
        ["replay", "--help"],
        ["report", "--help"],
        ["evals", "--help"],
        ["evals", "list", "--help"],
        ["evals", "register", "--help"],
        ["demo", "--help"],
    ],
)
def test_subcommand_help(args: list[str]) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output


# ---- init ---------------------------------------------------------------------


def test_init_scaffolds_files(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "evals" / "example.py").exists()
    assert (tmp_path / "aeh.toml").exists()
    assert (tmp_path / ".gitignore").exists()


def test_init_refuses_overwrite(tmp_path: Path) -> None:
    (tmp_path / "aeh.toml").write_text("# existing\n")
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 1
    assert (tmp_path / "aeh.toml").read_text() == "# existing\n"


def test_init_force_overwrites(tmp_path: Path) -> None:
    (tmp_path / "aeh.toml").write_text("# existing\n")
    result = runner.invoke(app, ["init", str(tmp_path), "--force"])
    assert result.exit_code == 0, result.output
    assert "port = 8000" in (tmp_path / "aeh.toml").read_text()


# ---- evals list / register ----------------------------------------------------


def test_evals_list_includes_builtins(tmp_path: Path) -> None:
    # Use a non-existent evals dir so only built-ins load.
    result = runner.invoke(app, ["evals", "list", "--evals", str(tmp_path / "missing")])
    assert result.exit_code == 0, result.output
    # Three built-ins per Component B.
    assert "latency" in result.stdout
    assert "cost" in result.stdout
    assert "tool_call" in result.stdout


def test_evals_register_loads_file(tmp_path: Path) -> None:
    evals_file = tmp_path / "my_eval.py"
    evals_file.write_text(
        "from agent_eval_harness import Trace\n"
        "from agent_eval_harness.engine import EvalReturn, evaluator\n"
        "\n"
        "@evaluator(name='my_test_eval', version='1.0', trigger='on_trace', threshold=1.0)\n"
        "def my_test_eval(trace: Trace) -> EvalReturn:\n"
        "    return EvalReturn.passed_()\n"
    )
    result = runner.invoke(app, ["evals", "register", str(evals_file)])
    assert result.exit_code == 0, result.output
    assert "my_test_eval" in result.stdout


def test_evals_register_missing_path() -> None:
    result = runner.invoke(app, ["evals", "register", "/no/such/path/aeh-cli"])
    # Typer exits 2 for argument validation (exists=True).
    assert result.exit_code == 2


# ---- replay -------------------------------------------------------------------


def test_replay_unknown_eval(tmp_path: Path) -> None:
    db = tmp_path / "test.duckdb"
    result = runner.invoke(
        app,
        [
            "replay",
            "--eval",
            "nope_not_real",
            "--since",
            "1h",
            "--db",
            str(db),
            "--evals",
            str(tmp_path / "missing"),
        ],
    )
    assert result.exit_code == 2
    assert "not registered" in result.output


def test_replay_dry_run_empty_db(tmp_path: Path) -> None:
    db = tmp_path / "empty.duckdb"
    result = runner.invoke(
        app,
        [
            "replay",
            "--eval",
            "trace_latency_under_5s",
            "--since",
            "1h",
            "--db",
            str(db),
            "--evals",
            str(tmp_path / "missing"),
            "--dry-run",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "0 trace" in result.output


# ---- report -------------------------------------------------------------------


def test_report_json_empty_db(tmp_path: Path) -> None:
    db = tmp_path / "empty.duckdb"
    result = runner.invoke(
        app,
        [
            "report",
            "--since",
            "1h",
            "--db",
            str(db),
            "--evals",
            str(tmp_path / "missing"),
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert "evals" in payload
    assert "regressions" in payload
    # Built-ins are listed even with zero results.
    names = {row["name"] for row in payload["evals"]}
    assert "trace_latency_under_5s" in names or len(names) >= 1


def test_report_markdown_empty_db(tmp_path: Path) -> None:
    db = tmp_path / "empty.duckdb"
    result = runner.invoke(
        app,
        [
            "report",
            "--since",
            "1h",
            "--db",
            str(db),
            "--evals",
            str(tmp_path / "missing"),
            "--format",
            "md",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "eval report" in result.output


def test_report_invalid_since(tmp_path: Path) -> None:
    db = tmp_path / "empty.duckdb"
    result = runner.invoke(
        app,
        ["report", "--since", "garbage", "--db", str(db)],
    )
    assert result.exit_code == 2


# ---- demo ---------------------------------------------------------------------


def test_demo_prints_panel() -> None:
    result = runner.invoke(app, ["demo"])
    assert result.exit_code == 0, result.output
    assert "docker compose" in result.output
    assert "seed_data" in result.output


# ---- ui (no bundle) -----------------------------------------------------------


def test_ui_missing_bundle(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ui", "--dist", str(tmp_path / "does-not-exist")])
    assert result.exit_code == 1
    assert "web bundle not found" in result.output
