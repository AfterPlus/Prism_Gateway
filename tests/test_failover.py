import httpx
import pytest

from conftest import chat
from test_guards import spend_rows


def set_mock(port, **cfg):
    httpx.post(f"http://127.0.0.1:{port}/admin/config", json=cfg).raise_for_status()


@pytest.fixture
def alpha_down():
    set_mock(19001, mode="down")
    yield
    set_mock(19001, mode="ok", fail_rate=0, latency_ms=0)


@pytest.fixture
def both_down():
    set_mock(19001, mode="down")
    set_mock(19002, mode="down")
    yield
    set_mock(19001, mode="ok", fail_rate=0, latency_ms=0)
    set_mock(19002, mode="ok", fail_rate=0, latency_ms=0)


async def test_failover_to_beta_when_alpha_down(client, alpha_down):
    r = await chat(client, "search")
    assert r.status_code == 200
    assert r.headers["x-prism-fallback"] == "true"
    assert r.headers["x-prism-provider"].startswith("beta/")


async def test_breaker_opens_after_repeated_failures(client, alpha_down):
    breaker = client._transport.app.state.breaker
    breaker.failures.clear()
    breaker.open_until.clear()
    for _ in range(3):
        r = await chat(client, "research")  # cache is off for this key, so every request reaches the providers
        assert r.status_code == 200
    assert "alpha" in breaker.open_until


async def test_all_providers_down_returns_502(client, both_down):
    r = await chat(client, "search")
    assert r.status_code == 502
    assert r.json()["error"]["type"] == "upstream_error"


async def test_failed_request_releases_reservation(client, both_down):
    await chat(client, "search")
    rows = await spend_rows()
    assert all(row.reserved == 0 for row in rows)