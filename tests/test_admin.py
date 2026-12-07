"""Admin API: token protection and usage totals that match what clients saw in the cost headers."""
from decimal import Decimal

from conftest import chat

ADMIN = {"Authorization": "Bearer change-me-admin-token"}  # the local dev token from .env


async def test_admin_requires_a_token(client):
    # TODO: GET /admin/logs with no headers            -> assert status 401
    # TODO: GET /admin/logs with "Bearer wrong-token"  -> assert status 401
    # TODO: GET /admin/logs with ADMIN                 -> assert status 200
    ...


async def test_every_admin_route_is_protected(client):
    for path in ("/admin/usage", "/admin/logs", "/admin/cache/stats", "/admin/providers/health"):
        # TODO: r = await client.get(path); assert r.status_code == 401
        ...


async def test_usage_total_equals_sum_of_cost_headers(client):
    # distinct prompts so none of them is a (free) cache hit
    rs = [await chat(client, "search", content=f"unique topic number {i}: explain {i * 7919} widgets") for i in range(4)]
    header_total = sum(Decimal(r.headers["x-prism-cost-usd"]) for r in rs)
    r = await client.get("/admin/usage?key=search", headers=ADMIN)
    # TODO: rows = r.json(); take the row for team "search"
    # TODO: assert Decimal(row["cost_usd"]) == header_total   (exact: money travels as a string, never a float)
    # TODO: assert row["requests"] == 4
    ...


async def test_cache_stats_count_hits_and_misses(client):
    await chat(client, "search", content="cache stats probe question")
    await chat(client, "search", content="cache stats probe question")  # second one is a hit
    r = await client.get("/admin/cache/stats", headers=ADMIN)
    # TODO: find the row for team "search"; assert hits == 1 and misses == 1 and hit_rate == 0.5
    ...


async def test_provider_health_lists_both_providers(client):
    r = await client.get("/admin/providers/health", headers=ADMIN)
    # TODO: assert both "alpha" and "beta" appear, each with state "closed"
    ...
