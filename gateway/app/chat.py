"""POST /v1/chat/completions. Pipeline order: key(401) -> allowlist(403) -> rate limit(429) -> resolve alias(404)
-> budget reserve(402) -> [cache: step 7] -> provider call -> cost + settle + log."""
import asyncio
import hashlib
import json
import time
import uuid
from decimal import Decimal
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from .db import SessionLocal
from .errors import (PrismError, authentication_error, invalid_request, model_not_allowed,
                     not_found, upstream_error)
from .guards import check_rate_limit, ensure_budget, estimate_cost, release_budget
from .models import ApiKey
from .providers import HttpProvider, ProviderError
from .registry import compute_cost
from .reqlog import write_log
from .failover import call_with_failover
from . import cache
from .embeddings import embed

router = APIRouter()


async def authenticate(request: Request) -> ApiKey:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer ") or not auth[7:].strip():
        raise authentication_error()
    h = hashlib.sha256(auth[7:].strip().encode()).hexdigest()
    async with SessionLocal() as s:
        key = await s.scalar(select(ApiKey).where(ApiKey.key_hash == h))
    if key is None or key.status != "active":
        raise authentication_error()
    return key


def fmt_cost(c) -> str:
    return format(c.normalize(), "f") if c else "0"


@router.post("/v1/chat/completions")
async def chat_completions(request: Request):
    t0 = time.perf_counter()
    request_id = "req_" + uuid.uuid4().hex[:20]
    reg, client = request.app.state.registry, request.app.state.http
    key_id, requested, reserved = None, None, Decimal(0)
    try:
        key = await authenticate(request)
        key_id = key.id
        try:
            body = await request.json()
        except ValueError:
            raise invalid_request("Body must be valid JSON")
        requested = body.get("model") if isinstance(body, dict) else None
        if not isinstance(requested, str) or not isinstance(body.get("messages"), list) or not body["messages"]:
            raise invalid_request("'model' (string) and non-empty 'messages' (array) are required")
        if requested not in key.model_allowlist:
            raise model_not_allowed(requested)
        await check_rate_limit(request.app.state.limiter, key, request_id)

        resolve_as = requested
        if requested == "auto":
            tier, p = await classify(cache.prompt_text(body))
            resolve_as, auto_reason = tier, f"auto: {tier} (p_hard={p:.2f})"
        chain, reason = reg.resolve(resolve_as)
        if requested == "auto":
            reason = auto_reason
    
        chain, reason = reg.resolve(requested)
        if chain is None:
            raise not_found(requested)
        est = estimate_cost(reg, chain, body)
        await ensure_budget(key, est)
        reserved = est
        if body.get("stream"):
            resp = await _stream(reg, client, chain, body, reason, request_id, key_id, requested, t0, reserved)
            reserved = Decimal(0)  # the stream generator settles it
            return resp

        vector = None
        if key.cache_enabled:
            vector = await embed(cache.prompt_text(body))
            async with SessionLocal() as s:
                hit = await cache.lookup(s, key, chain[0], body, vector)
            if hit is not None:
                await write_log(request_id=request_id, key_id=key_id, requested_model=requested,
                                status="cache_hit", resolved_provider="cache", resolved_model=chain[0],
                                cost=Decimal(0), cache="hit", route_reason=reason,
                                latency_ms=int((time.perf_counter() - t0) * 1000), reserved=reserved)
                reserved = Decimal(0)  # settled
                return JSONResponse(hit, headers={
                    "x-prism-provider": "cache", "x-prism-cache": "hit", "x-prism-fallback": "false",
                    "x-prism-cost-usd": "0", "x-prism-request-id": request_id})

        result = await call_with_failover(reg, client, request.app.state.breaker, chain, body)
        data, pname, model = result["data"], result["provider"], result["model"]
        fallback, retries = result["fallback"], result["retry_count"]
        usage = data.get("usage") or {}
        pt, ct = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = compute_cost(reg.prices, model, pt, ct)
        await write_log(request_id=request_id, key_id=key_id, requested_model=requested, status="ok",
                        resolved_provider=pname, resolved_model=model, prompt_tokens=pt, completion_tokens=ct,
                        cost=cost, cache="miss", fallback=fallback, route_reason=reason, retries=retries,
                        latency_ms=int((time.perf_counter() - t0) * 1000), reserved=reserved)
        reserved = Decimal(0)  # settled
        if vector is not None:
            async with SessionLocal() as s:
                await cache.store(s, key, chain[0], body, vector, data)
        return JSONResponse(data, headers={
            "x-prism-provider": f"{pname}/{model}", "x-prism-cache": "miss",
            "x-prism-fallback": "true" if fallback else "false", "x-prism-cost-usd": fmt_cost(cost),
            "x-prism-request-id": request_id})
    except PrismError as e:
        await write_log(request_id=request_id, key_id=key_id, requested_model=requested, status=e.log_status,
                        latency_ms=int((time.perf_counter() - t0) * 1000), reserved=reserved)
        raise
    except Exception:
        if reserved:
            await release_budget(key_id, reserved)
        raise


_bg: set = set()  # keeps log-writing tasks alive after a client disconnect


async def _stream(reg, client, chain, body, reason, request_id, key_id, requested, t0, reserved):
    """Pass SSE lines straight through. Headers are sent only after the first upstream line arrived,
    so until then we can still fail over. After that, a failure ends the stream with an error event."""
    opened, retries = None, 0
    for i, model in enumerate(chain):
        pname = reg.provider_for_model(model)
        base_url, api_key = reg.providers[pname]
        try:
            opened = (await HttpProvider(pname, base_url, api_key, client).open_stream(model, body),
                      pname, model, i > 0)
            break
        except ProviderError:
            retries += 1  # TODO step 6: retry/backoff + circuit breaker
    if opened is None:
        raise upstream_error()
    up, pname, model, fallback = opened

    async def gen():
        usage, status = None, "ok"
        try:
            line = up.first
            while True:
                if line.startswith("data: ") and line[6:].strip() != "[DONE]":
                    try:
                        obj = json.loads(line[6:])
                        usage = obj.get("usage") or usage
                    except ValueError:
                        pass
                yield line + "\n"
                try:
                    line = await up.lines.__anext__()
                except StopAsyncIteration:
                    break
        except Exception:  # upstream died mid-stream (cannot fail over: tokens already sent)
            status = "stream_aborted"
            err = {"error": {"message": "Upstream failed mid-stream", "type": "upstream_error", "code": "upstream_error"}}
            yield "data: " + json.dumps(err) + "\n\n"
        finally:
            if status == "ok" and usage is None:
                status = "stream_aborted"  # client left before the usage chunk
            await up.aclose()
            pt = int((usage or {}).get("prompt_tokens", 0))
            ct = int((usage or {}).get("completion_tokens", 0))
            cost = compute_cost(reg.prices, model, pt, ct)
            task = asyncio.ensure_future(write_log(
                request_id=request_id, key_id=key_id, requested_model=requested, status=status,
                resolved_provider=pname, resolved_model=model, prompt_tokens=pt, completion_tokens=ct,
                cost=cost, cache="miss", fallback=fallback, route_reason=reason, retries=retries,
                latency_ms=int((time.perf_counter() - t0) * 1000), reserved=reserved))
            _bg.add(task)
            task.add_done_callback(_bg.discard)
            await asyncio.shield(task)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={
        "x-prism-provider": f"{pname}/{model}", "x-prism-cache": "miss",
        "x-prism-fallback": "true" if fallback else "false", "x-prism-request-id": request_id,
        "cache-control": "no-cache", "x-accel-buffering": "no"})
