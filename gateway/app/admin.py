import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import func, select
from .config import settings
from .db import SessionLocal
from .errors import authentication_error
from .models import ApiKey, RequestLog

async def require_admin(authorization: str = Header(default="")):
    token = authorization[7:] if authorization.lower().startswith("bearer ") else ""
    # compare_digest takes the same time however many characters match: no timing leak
    if not secrets.compare_digest(token, settings.admin_token):
        raise authentication_error()

# every route in this router needs the admin token
router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])

def money(x) -> str:
    return format(x, "f")  # Decimal -> string: never float, or totals stop matching the headers

@router.get("/logs")
async def logs(key: str | None = None, limit: int = 50):
    limit = max(1, min(limit, 500))
    q = (select(RequestLog, ApiKey.team)
         .join(ApiKey, ApiKey.id == RequestLog.key_id, isouter=True)  # outer: unknown keys have no key row
         .order_by(RequestLog.created_at.desc()).limit(limit))
    if key:
        q = q.where(ApiKey.team == key)
    async with SessionLocal() as s:
        rows = (await s.execute(q)).all()
    return [{
        "request_id": r.request_id, "team": team, "time": r.created_at.isoformat(),
        "requested_model": r.requested_model, "resolved": f"{r.resolved_provider}/{r.resolved_model}",
        "status": r.status, "cache": r.cache, "fallback": r.fallback, "route_reason": r.route_reason,
        "retries": r.retries, "latency_ms": r.latency_ms, "cost_usd": money(r.cost_usd),
        "tokens": r.prompt_tokens + r.completion_tokens,
    } for r, team in rows]

@router.get("/usage")
async def usage(key: str | None = None, from_: datetime | None = Query(None, alias="from"),
                to: datetime | None = None):
    billed_statuses = ("ok", "cache_hit", "stream_aborted")

    q = (
        select(
            ApiKey.team,
            func.count(RequestLog.id).label("requests"),
            func.coalesce(
                func.sum(RequestLog.cost_usd), 0
            ).label("cost_usd"),
            func.coalesce(
                func.sum(
                    RequestLog.prompt_tokens + RequestLog.completion_tokens
                ), 0
            ).label("tokens"),
        )
        .join(ApiKey, ApiKey.id == RequestLog.key_id)
        .where(RequestLog.status.in_(billed_statuses))
        .group_by(ApiKey.team)
    )

    if key:
        q = q.where(ApiKey.team == key)

    if from_:
        q = q.where(RequestLog.created_at >= from_)

    if to:
        q = q.where(RequestLog.created_at <= to)

    async with SessionLocal() as s:
        rows = (await s.execute(q)).all()

    return [
        {
            "team": team,
            "requests": requests,
            "cost_usd": money(cost_usd),
            "tokens": tokens,
        }
        for team, requests, cost_usd, tokens in rows
    ]

@router.get("/cache/stats")
async def cache_stats():
    q = ( select(ApiKey.team, func.count().filter(RequestLog.cache == "hit").label("hits"), func.count().filter(RequestLog.cache == "miss").label("misses"),).join(ApiKey, ApiKey.id == RequestLog.key_id)
         .where(RequestLog.status.in_(("ok", "cache_hit")))  # rejected requests never reached the cache
         .group_by(ApiKey.team))
    async with SessionLocal() as s:
        rows = (await s.execute(q)).all()

    result = []

    for team, hits, misses in rows:
        total = hits + misses
        hit_rate = hits / total if total else 0
        result.append({"team": team, "hits": hits, "misses": misses, "hit_rate": hit_rate,})
    return result

@router.get("/providers/health")
async def providers_health(request: Request):
    registry = request.app.state.registry
    breaker = request.app.state.breaker
    return [
        {
            "provider": name,
            "state": breaker.state(name),
        }
        for name in registry.providers
    ]