"""POST /v1/chat/completions. Pipeline order: key(401) -> allowlist(403) -> [rate limit, budget: step 5]
-> resolve alias (404) -> [cache: step 7] -> provider call -> cost + log."""
import hashlib
import time
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from .db import SessionLocal
from .errors import (PrismError, authentication_error, invalid_request, model_not_allowed,
                     not_found, upstream_error)
from .models import ApiKey
from .providers import HttpProvider, ProviderError
from .registry import compute_cost
from .reqlog import write_log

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
    key_id, requested = None, None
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
        chain, reason = reg.resolve(requested)
        if chain is None:
            raise not_found(requested)
        if body.get("stream"):
            raise PrismError(501, "not_implemented", "Streaming arrives in step 4", "rejected_invalid")

        data, served, retries = None, None, 0
        for i, model in enumerate(chain):
            pname = reg.provider_for_model(model)
            base_url, api_key = reg.providers[pname]
            try:
                data = await HttpProvider(pname, base_url, api_key, client).complete(model, body)
                served = (pname, model, i > 0)
                break
            except ProviderError:
                retries += 1  # TODO step 6: real retry/backoff + circuit breaker
        if data is None:
            raise upstream_error()

        pname, model, fallback = served
        usage = data.get("usage") or {}
        pt, ct = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = compute_cost(reg.prices, model, pt, ct)
        await write_log(request_id=request_id, key_id=key_id, requested_model=requested, status="ok",
                        resolved_provider=pname, resolved_model=model, prompt_tokens=pt, completion_tokens=ct,
                        cost=cost, cache="miss", fallback=fallback, route_reason=reason, retries=retries,
                        latency_ms=int((time.perf_counter() - t0) * 1000))
        return JSONResponse(data, headers={
            "x-prism-provider": f"{pname}/{model}", "x-prism-cache": "miss",
            "x-prism-fallback": "true" if fallback else "false", "x-prism-cost-usd": fmt_cost(cost),
            "x-prism-request-id": request_id})
    except PrismError as e:
        await write_log(request_id=request_id, key_id=key_id, requested_model=requested, status=e.log_status,
                        latency_ms=int((time.perf_counter() - t0) * 1000))
        raise
