"""Writes the request_logs row and settles the budget reservation in one transaction."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from .db import SessionLocal
from .models import RequestLog, Spend

BILLED = ("ok", "cache_hit", "stream_aborted")


async def write_log(*, request_id, key_id, requested_model, status, resolved_provider=None, resolved_model=None,
                    prompt_tokens=0, completion_tokens=0, cost=Decimal(0), cache="miss", fallback=False,
                    route_reason=None, retries=0, latency_ms=0, reserved=Decimal(0)):
    """`reserved` is the amount held by the budget guard; it is released here whatever the outcome."""
    async with SessionLocal() as s, s.begin():
        s.add(RequestLog(request_id=request_id, key_id=key_id, requested_model=requested_model,
                         resolved_provider=resolved_provider, resolved_model=resolved_model, status=status,
                         prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, cost_usd=cost,
                         cache=cache, fallback=fallback, route_reason=route_reason, retries=retries,
                         latency_ms=latency_ms))
        if key_id is None:
            return
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        if status in BILLED:
            ins = insert(Spend).values(key_id=key_id, month=month, spent=cost, prompt_tokens=prompt_tokens,
                                       completion_tokens=completion_tokens, requests=1)
            await s.execute(ins.on_conflict_do_update(
                index_elements=["key_id", "month"],
                set_=dict(spent=Spend.spent + ins.excluded.spent,
                          reserved=Spend.reserved - reserved,
                          prompt_tokens=Spend.prompt_tokens + ins.excluded.prompt_tokens,
                          completion_tokens=Spend.completion_tokens + ins.excluded.completion_tokens,
                          requests=Spend.requests + 1)))
        elif reserved:
            await s.execute(update(Spend).where(Spend.key_id == key_id, Spend.month == month)
                            .values(reserved=Spend.reserved - reserved))
