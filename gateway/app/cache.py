import hashlib
import json

from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from .models import CacheEntry

TTL = timedelta(hours=24)

def prompt_text(body) -> str:
    return "\n".join(message["content"] for message in body["messages"])

def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()

def params_hash(body) -> str:
    params = {
        "t": body.get("temperature"),
        "m": body.get("max_tokens")
    }
    serialized = json.dumps(params, sort_keys=True)
    return hashlib.sha256(serialized.encode()).hexdigest()

async def lookup(session, key, model, body, vector):
    now = datetime.now(timezone.utc)

    base = (
        CacheEntry.key_id == key.id,
        CacheEntry.model == model,
        CacheEntry.params_hash == params_hash(body),
        CacheEntry.expires_at > now
    )

    # 1. Exact match
    exact_query = (select(CacheEntry).where(*base,CacheEntry.prompt_hash == sha(prompt_text(body))).limit(1))

    result = await session.execute(exact_query)
    entry = result.scalar_one_or_none()

    # 2. Similarity match (only if exact match misses)
    if entry is None:
        distance = CacheEntry.embedding.cosine_distance(vector)

        similar_query = (select(CacheEntry, distance).where(*base).order_by(distance).limit(1))

        result = await session.execute(similar_query)
        row = result.first()

        if row is not None:
            candidate, similarity_distance = row

            if (1 - similarity_distance) >= float(key.cache_threshold): entry = candidate

    # 3. Cache hit
    if entry is not None:
        entry.hit_count += 1
        await session.commit()
        return entry.response
    # 4. Cache miss
    return None


def params_hash(body) -> str:
    params = {
        "t": body.get("temperature"),
        "m": body.get("max_tokens")
    }

    serialized = json.dumps(params, sort_keys=True)

    return hashlib.sha256(serialized.encode()).hexdigest()


body = {
    "temperature": 0.7,
    "max_tokens": 100
}

print(params_hash(body))