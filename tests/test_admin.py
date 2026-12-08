
"""Admin API: token protection and usage totals that match what clients saw in the cost headers."""
from decimal import Decimal

from conftest import chat

ADMIN = {"Authorization": "Bearer change-me-admin-token"}  # the local dev token from .env


async def test_admin_requires_a_token(client):
    # No token -> 401
    r = await client.get("/admin/logs")
    assert r.status_code == 401

    # Wrong token -> 401
    r = await client.get(
        "/admin/logs",
        headers={"Authorization": "Bearer wrong-token"}
    )
    assert r.status_code == 401

    # Correct token -> 200
    r = await client.get("/admin/logs", headers=ADMIN)
    assert r.status_code == 200


async def test_every_admin_route_is_protected(client):
    for path in (
            "/admin/usage",
            "/admin/logs",
            "/admin/cache/stats",
            "/admin/providers/health"
    ):
        r = await client.get(path)
        assert r.status_code == 401


async def test_usage_total_equals_sum_of_cost_headers(client):
    # Distinct prompts so none of them is a (free) cache hit
    rs = [
        await chat(
            client,
            "search",
            content=f"unique topic number {i}: explain {i * 7919} widgets"
        )
        for i in range(4)
    ]

    # Calculate total cost from response headers
    header_total = sum(
        Decimal(r.headers["x-prism-cost-usd"])
        for r in rs
    )

    # Get usage information from admin API
    r = await client.get("/admin/usage?key=search", headers=ADMIN)
    assert r.status_code == 200

    rows = r.json()

    # Find the row belonging to the search team
    row = next(row for row in rows if row["team"] == "search")

    # Verify total cost and request count
    assert Decimal(row["cost_usd"]) == header_total
    assert row["requests"] == 4


async def test_cache_stats_count_hits_and_misses(client):
    # First request -> cache miss
    await chat(
        client,
        "search",
        content="cache stats probe question"
    )

    # Second request -> cache hit
    await chat(
        client,
        "search",
        content="cache stats probe question"
    )

    r = await client.get("/admin/cache/stats", headers=ADMIN)
    assert r.status_code == 200

    rows = r.json()

    # Find the search team's cache statistics
    row = next(row for row in rows if row["team"] == "search")

    assert row["hits"] == 1
    assert row["misses"] == 1
    assert row["hit_rate"] == 0.5


async def test_provider_health_lists_both_providers(client):
    r = await client.get("/admin/providers/health", headers=ADMIN)
    assert r.status_code == 200

    rows = r.json()

    # Convert provider health response into a lookup dictionary
    providers = {
        row["provider"]: row["state"]
        for row in rows
    }

    assert providers["alpha"] == "closed"
    assert providers["beta"] == "closed"
