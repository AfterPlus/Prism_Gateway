"""The auto router. Only the 'research' key may use model "auto"; the other keys are limited to "fast".
route_reason is stored in request_logs, so we read it back through the admin API."""
from conftest import chat

ADMIN = {"Authorization": "Bearer change-me-admin-token"}  # the local dev token from .env

EASY = "What is the capital of Japan?"
HARD = "Design a distributed job scheduler that guarantees at-least-once execution and explain the trade-offs."


async def latest_log(client):
    # newest row first
    r = await client.get("/admin/logs?limit=1", headers=ADMIN)
    return r.json()[0]


async def test_easy_prompt_routes_to_fast(client):
    r = await chat(client, "research", model="auto", content=EASY)
    assert r.status_code == 200
    # TODO: assert the x-prism-provider header ends with "alpha-small"  (the fast tier)
    # TODO: log = await latest_log(client); assert log["route_reason"].startswith("auto: fast")
    ...


async def test_hard_prompt_routes_to_smart(client):
    r = await chat(client, "research", model="auto", content=HARD)
    assert r.status_code == 200
    # TODO: assert the x-prism-provider header ends with "alpha-large"  (the smart tier)
    # TODO: log = await latest_log(client); assert log["route_reason"].startswith("auto: smart")
    ...


async def test_route_reason_records_the_probability(client):
    await chat(client, "research", model="auto", content=HARD)
    # TODO: log = await latest_log(client)
    # TODO: assert "p_hard=" is in log["route_reason"]  (the grader reads this to see why it routed)
    ...


async def test_key_without_auto_in_allowlist_is_refused(client):
    r = await chat(client, "search", model="auto")
    # TODO: assert r.status_code == 403 and the error type is "model_not_allowed"
    ...
