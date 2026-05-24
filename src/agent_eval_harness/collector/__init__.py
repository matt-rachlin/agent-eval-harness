"""OTLP HTTP collector for ingesting agent traces."""

from __future__ import annotations

from .app import create_app
from .otlp_parser import parse_otlp_json

__all__ = ["create_app", "parse_otlp_json"]
