from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from agent_eval_harness.collector.app import create_app
from agent_eval_harness.storage.duckdb_store import DuckDBStore


@pytest_asyncio.fixture
async def store(tmp_path: Path) -> AsyncIterator[DuckDBStore]:
    db_path = tmp_path / "aeh.duckdb"
    s = DuckDBStore(db_path)
    await s.init_schema()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def collector_client(store: DuckDBStore) -> TestClient:
    app = create_app(store)
    return TestClient(app)
