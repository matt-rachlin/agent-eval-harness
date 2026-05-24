"""Shared Rich console and small parsing helpers used by CLI commands."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from rich.console import Console

# Single shared console; tests can capture its output via console.capture().
console = Console()
err_console = Console(stderr=True)

_DURATION_RE = re.compile(r"^(?P<n>\d+)(?P<unit>[smhdw])$")
_UNIT_TO_SECONDS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86_400,
    "w": 7 * 86_400,
}


def parse_duration_or_iso(value: str, *, now: datetime | None = None) -> datetime:
    """Parse a duration shorthand (e.g. ``7d``, ``1h``) or ISO-8601 timestamp.

    Duration values are interpreted as "now minus this many units" and returned
    as a UTC ``datetime``. ISO inputs missing a timezone are assumed to be UTC.
    Raises :class:`ValueError` on unparseable input.
    """

    if not value:
        raise ValueError("duration/timestamp is required")

    now = now or datetime.now(UTC)
    match = _DURATION_RE.match(value.strip().lower())
    if match:
        n = int(match.group("n"))
        seconds = n * _UNIT_TO_SECONDS[match.group("unit")]
        return now - timedelta(seconds=seconds)

    # ISO-8601 fallback. ``Z`` suffix is not understood by fromisoformat <3.11
    # in all forms; normalize it.
    iso = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise ValueError(
            f"invalid duration or ISO-8601 timestamp: {value!r} "
            "(examples: 7d, 24h, 30m, 2026-05-20T00:00:00Z)"
        ) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


__all__ = ["console", "err_console", "parse_duration_or_iso"]
