"""Rate limit (Redis Lua, atomic) and budget (Postgres reserve/settle, atomic conditional UPDATE)."""
from datetime import datetime, timezone
from decimal import Decimal

from redis.exceptions import RedisError
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from .db import SessionLocal
from .errors import PrismError, budget_exceeded, rate_limited
from .models import Spend
from .registry import compute_cost

# Sliding window in a sorted set. Check + add happen in one atomic script, so 50 parallel
# requests cannot all observe "under the limit". Time comes from Redis, so workers agree.
SLIDING_WINDOW_LUA = """
local t = redis.call('TIME')
local now = t[1] * 1000 + math.floor(t[2] / 1000)
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then
  return 0
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window)
return 1
"""

DEFAULT_COMPLETION_ESTIMATE = 8  # tokens reserved when the caller sets no max_tokens


def register_limiter(redis):
    return redis.register_script(SLIDING_WINDOW_LUA)


async def check_rate_limit(limiter, key, request_id: str):
    try:
        ok = await limiter(keys=[f"rl:{key.id}"], args=[60_000, key.requests_per_minute, request_id])
    except RedisError:
        # Fail closed: better to reject than to over-admit when we cannot count.
        raise PrismError(503, "rate_limiter_unavailable", "Rate limiter unavailable, try again",
                         "rejected_rate_limit")
    if not ok:
        raise rate_limited(key.requests_per_minute)


def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def estimate_cost(reg, chain, body) -> Decimal:
    """Worst case over the fallback chain: prompt tokens (~4 chars each) + max_tokens."""
    chars = sum(len(str(m.get("content", ""))) for m in body["messages"] if isinstance(m, dict))
    prompt_tokens = chars // 4 + 1
    mt = body.get("max_tokens") or body.get("max_completion_tokens")
    completion = mt if isinstance(mt, int) and mt > 0 else DEFAULT_COMPLETION_ESTIMATE
    return max(compute_cost(reg.prices, m, prompt_tokens, completion) for m in chain)


async def reserve_budget(key, est: Decimal) -> bool:
    """Atomically hold `est` against the monthly budget. False if it does not fit."""
    month = _month()
    async with SessionLocal() as s, s.begin():
        await s.execute(insert(Spend).values(key_id=key.id, month=month).on_conflict_do_nothing())
        r = await s.execute(
            update(Spend)
            .where(Spend.key_id == key.id, Spend.month == month,
                   Spend.spent + Spend.reserved + est <= key.monthly_budget_usd)
            .values(reserved=Spend.reserved + est))
        return r.rowcount == 1


async def release_budget(key_id: int, est: Decimal):
    async with SessionLocal() as s, s.begin():
        await s.execute(update(Spend).where(Spend.key_id == key_id, Spend.month == _month())
                        .values(reserved=Spend.reserved - est))


async def ensure_budget(key, est: Decimal):
    if not await reserve_budget(key, est):
        raise budget_exceeded(key.monthly_budget_usd)
