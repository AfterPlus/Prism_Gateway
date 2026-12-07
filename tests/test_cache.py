
from decimal import Decimal

from conftest import chat

# Pair A from data/sample_requests.jsonl.
# Measured similarity: a1~a2 = 0.982, a1~a3 = 0.849.

A1 = "How do I reset my password on the dashboard?"
A2 = "What are the steps to reset my dashboard password?"
A3 = "How do I reset my two-factor authentication on the dashboard?"


async def test_exact_repeat_is_a_free_hit(client):
    first = await chat(client, "search", content=A1)
    second = await chat(client, "search", content=A1)

    assert first.headers["x-prism-cache"] == "miss"
    assert second.headers["x-prism-cache"] == "hit"

    assert Decimal(second.headers["x-prism-cost-usd"]) == 0

    assert second.json() == first.json()


async def test_paraphrase_hits(client):
    await chat(client, "search", content=A1)

    r = await chat(client, "search", content=A2)

    assert r.headers["x-prism-cache"] == "hit"


async def test_near_miss_does_not_hit(client):
    await chat(client, "search", content=A1)

    r = await chat(client, "search", content=A3)

    assert r.headers["x-prism-cache"] == "miss"


async def test_cache_is_isolated_between_keys(client):
    await chat(client, "search", content=A1)

    r = await chat(client, "free", content=A1)

    assert r.headers["x-prism-cache"] == "miss"


async def test_different_parameters_do_not_share_an_entry(client):
    await chat(client, "search", content=A1, temperature=0.0)

    r = await chat(client, "search", content=A1, temperature=1.0)

    assert r.headers["x-prism-cache"] == "miss"


async def test_cache_off_key_never_hits(client):
    first = await chat(client, "research", content=A1)

    second = await chat(client, "research", content=A1)

    assert first.headers["x-prism-cache"] == "miss"
    assert second.headers["x-prism-cache"] == "miss"
