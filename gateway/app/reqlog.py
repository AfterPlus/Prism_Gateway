"""Writes the request_logs row and (for successes) the spend counters in one transaction."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert

from .db import SessionLocal
from .models import RequestLog, Spend


async def write_log(*, request_id, key_id, requested_model, status, resolved_provider=None, resolved_model=None,
                    prompt_tokens=0, completion_tokens=0, cost=Decimal(0), cache="miss", fallback=False,
                    route_reason=None, retries=0, latency_ms=0):
    async with SessionLocal() as s, s.begin():
        s.add(RequestLog(request_id=request_id, key_id=key_id, requested_model=requested_model,
                         resolved_provider=resolved_provider, resolved_model=resolved_model, status=status,
                         prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, cost_usd=cost,
                         cache=cache, fallback=fallback, route_reason=route_reason, retries=retries,
                         latency_ms=latency_ms))
        if key_id is not None and status in ("ok", "cache_hit", "stream_aborted"):
            month = datetime.now(timezone.utc).strftime("%Y-%m")
            ins = insert(Spend).values(key_id=key_id, month=month, spent=cost, prompt_tokens=prompt_tokens,
                                       completion_tokens=completion_tokens, requests=1)
            await s.execute(ins.on_conflict_do_update(
                index_elements=["key_id", "month"],
                set_=dict(spent=Spend.spent + ins.excluded.spent,
                          prompt_tokens=Spend.prompt_tokens + ins.excluded.prompt_tokens,
                          completion_tokens=Spend.completion_tokens + ins.excluded.completion_tokens,
                          requests=Spend.requests + 1)))
