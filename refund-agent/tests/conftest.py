"""Offline test setup: real Postgres and real MCP servers, a scripted fake model, an in-memory checkpointer."""
import asyncio
import os

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql://postgres@127.0.0.1:5433/refund")

from refund_agent import llm, run, seed, tools  # noqa: E402
from refund_agent.retrieval.ingest import ingest  # noqa: E402
from tests.fakes import FakeClient  # noqa: E402


@pytest.fixture(scope="session")
def loop():
    lp = asyncio.new_event_loop()
    yield lp
    lp.run_until_complete(tools.close())
    lp.close()


@pytest.fixture(scope="session", autouse=True)
def world(loop):
    seed.schema()
    seed.reset()
    seed.data()
    ingest()
    llm.set_client(FakeClient())
    run.reset_app()
    loop.run_until_complete(run.app(memory=True))
    yield


@pytest.fixture
def go(loop):
    def _go(coro):
        return loop.run_until_complete(coro)
    return _go
