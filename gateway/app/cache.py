import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .models import CacheEntry

TTL = timedelta(hours=24)


def prompt_text(body) -> str:
    # content can be a string, None, or a list of parts: str() keeps this from crashing
    return "\n".join(str(m.get("content") or "") for m in body["messages"])


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def params_hash(body) -> str:
    params = {"t": body.get("temperature"), "m": body.get("max_tokens")}
    return sha(json.dumps(params, sort_keys=True))


async def lookup(session, key, model, body, vector):
    now = datetime.now(timezone.utc)
    # key_id in every query = tenant isolation: one team never sees another team's answers
    base = (
        CacheEntry.key_id == key.id,
        CacheEntry.model == model,
        CacheEntry.params_hash == params_hash(body),
        CacheEntry.expires_at > now,
    )

    # 1. exact match
    entry = await session.scalar(
        select(CacheEntry).where(*base, CacheEntry.prompt_hash == sha(prompt_text(body))).limit(1))

    # 2. similarity match, only if the exact lookup missed
    if entry is None and key.cache_threshold is not None:
        distance = CacheEntry.embedding.cosine_distance(vector)
        row = (await session.execute(
            select(CacheEntry, distance).where(*base).order_by(distance).limit(1))).first()
        if row is not None and (1 - row[1]) >= float(key.cache_threshold):
            entry = row[0]

    if entry is None:
        return None  # miss
    entry.hit_count += 1
    await session.commit()
    return entry.response


async def store(session, key, model, body, vector, response):
    session.add(CacheEntry(
        key_id=key.id, model=model, params_hash=params_hash(body),
        prompt_hash=sha(prompt_text(body)), embedding=vector, response=response,
        expires_at=datetime.now(timezone.utc) + TTL))
    await session.commit()
