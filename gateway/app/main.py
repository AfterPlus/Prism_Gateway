"""Prism gateway entrypoint."""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from .chat import router as chat_router
import redis.asyncio as aioredis
from .config import settings
from .embeddings import load_model
from .routing.classify import load_router
from .guards import register_limiter
from .db import SessionLocal, engine
from .errors import PrismError, prism_error_handler
from .providers import make_client
from .registry import load_registry
from .breaker import CircuitBreaker
from .admin import router as admin_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with SessionLocal() as s:
        app.state.registry = await load_registry(s)
    app.state.http = make_client()
    app.state.redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    app.state.limiter = register_limiter(app.state.redis)
    app.state.breaker = CircuitBreaker()
    await asyncio.to_thread(load_model)  # load once at startup, off the event loop
    await asyncio.to_thread(load_router)
    yield
    await app.state.redis.aclose()
    await app.state.http.aclose()
    await engine.dispose()


app = FastAPI(title="Prism LLM Gateway", lifespan=lifespan)
app.add_exception_handler(PrismError, prism_error_handler)
app.include_router(chat_router)
app.include_router(admin_router)


@app.get("/health")
async def health():
    return {"status": "ok"}

# TODO step 9: /admin/usage, /admin/logs, /admin/cache/stats, /admin/providers/health
