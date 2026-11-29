import asyncio
from decimal import Decimal

from sqlalchemy import text

from app.db import engine
from conftest import chat


async def spend_rows():
    async with engine.connect() as c:
        return (await c.execute(text(
            "select a.team, s.spent, s.reserved, s.requests from spend s join api_keys a on a.id=s.key_id"
        ))).all()


async def test_rate_limit_no_over_admission(client):
    """200 simultaneous requests at a key allowed 10/minute: exactly 10 get through."""
    rs = await asyncio.gather(*[chat(client, "free", content=f"q{i}") for i in range(200)])
    codes = [r.status_code for r in rs]
    assert codes.count(200) == 10
    assert codes.count(429) == 190
    assert rs[codes.index(429)].json()["error"]["type"] == "rate_limit_exceeded"


async def test_budget_concurrent_single_admission(client):
    """Budget fits one reservation; 20 simultaneous requests must admit exactly one."""
    rs = await asyncio.gather(*[chat(client, "budget") for _ in range(20)])
    codes = [r.status_code for r in rs]
    assert codes.count(200) == 1
    assert codes.count(402) == 19
    assert rs[codes.index(402)].json()["error"]["type"] == "budget_exceeded"
    (row,) = await spend_rows()
    assert row.reserved == 0  # every reservation released or settled


async def test_budget_demo_one_through_then_rejected(client):
    assert (await chat(client, "budget")).status_code == 200
    assert (await chat(client, "budget")).status_code == 402


async def test_header_costs_reconcile_with_spend(client):
    rs = [await chat(client, "search", content=f"question {i}") for i in range(5)]
    total = sum(Decimal(r.headers["x-prism-cost-usd"]) for r in rs)
    (row,) = await spend_rows()
    assert row.spent == total and row.requests == 5 and row.reserved == 0


async def test_allowlist_blocks_smart_for_search_key(client):
    r = await chat(client, "search", model="smart")
    assert r.status_code == 403 and r.json()["error"]["type"] == "model_not_allowed"


async def test_unknown_key_is_401(client):
    r = await client.post("/v1/chat/completions", headers={"Authorization": "Bearer nope"},
                          json={"model": "fast", "messages": [{"role": "user", "content": "x"}]})
    assert r.status_code == 401
