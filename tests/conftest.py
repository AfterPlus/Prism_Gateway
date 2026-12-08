"""Real Postgres (pgvector) + real Redis in throwaway containers, plus two mock providers as subprocesses.
Race conditions only show up against the real thing, so nothing here is mocked at the DB/Redis layer."""
import atexit
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

REPO = Path(__file__).resolve().parents[1]
GATEWAY = REPO / "gateway"

_pg = PostgresContainer("pgvector/pgvector:pg16", username="prism", password="test", dbname="prism")
_redis = RedisContainer("redis:7-alpine")
_pg.start()
_redis.start()
_mocks = [subprocess.Popen([sys.executable, str(REPO / "scripts" / "mock_provider.py"), "--port", str(p),
                            "--name", n], stdout=subprocess.DEVNULL) for p, n in ((19001, "alpha"), (19002, "beta"))]


def _stop():
    for m in _mocks:
        m.terminate()
    _pg.stop()
    _redis.stop()


atexit.register(_stop)

os.environ.update(
    DATABASE_URL=f"postgresql+asyncpg://prism:test@{_pg.get_container_host_ip()}:{_pg.get_exposed_port(5432)}/prism",
    REDIS_URL=f"redis://{_redis.get_container_host_ip()}:{_redis.get_exposed_port(6379)}/0",
    PROVIDER_ALPHA_URL="http://127.0.0.1:19001/v1", PROVIDER_BETA_URL="http://127.0.0.1:19002/v1")

for _ in range(50):  # wait for the mocks
    try:
        httpx.get("http://127.0.0.1:19001/health").raise_for_status()
        httpx.get("http://127.0.0.1:19002/health").raise_for_status()
        break
    except httpx.HTTPError:
        time.sleep(0.2)

for cmd in (["-m", "alembic", "upgrade", "head"], ["-m", "app.cli", "seed"]):
    subprocess.run([sys.executable, *cmd], cwd=GATEWAY, env=os.environ, check=True)

KEYS = {"search": "prism-sk-search-1a2b3c", "free": "prism-sk-free-7g8h9i",
        "budget": "prism-sk-budget-demo-0j1k2l", "research": "prism-sk-research-4d5e6f"}


@pytest_asyncio.fixture(scope="session")
async def client():
    from app.main import app
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://prism",
                                     timeout=60) as c:
            yield c


@pytest_asyncio.fixture(autouse=True)
async def clean_state(client):
    """Fresh state per test: empty spend, logs and cache, flush Redis rate-limit windows, close all circuits."""
    from sqlalchemy import text
    from app.db import engine
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE spend, request_logs, cache_entries"))
    await client._transport.app.state.redis.flushdb()
    breaker = client._transport.app.state.breaker  # an open circuit from one test must not leak into the next
    breaker.failures.clear()
    breaker.open_until.clear()


def chat(client, key, content="hello", model="fast", **extra):
    return client.post("/v1/chat/completions", headers={"Authorization": f"Bearer {KEYS[key]}"},
                       json={"model": model, "messages": [{"role": "user", "content": content}], **extra})
