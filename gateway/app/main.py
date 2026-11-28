"""Prism gateway entrypoint."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .chat import router as chat_router
from .db import SessionLocal, engine
from .errors import PrismError, prism_error_handler
from .providers import make_client
from .registry import load_registry


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with SessionLocal() as s:
        app.state.registry = await load_registry(s)
    app.state.http = make_client()
    yield
    await app.state.http.aclose()
    await engine.dispose()


app = FastAPI(title="Prism LLM Gateway", lifespan=lifespan)
app.add_exception_handler(PrismError, prism_error_handler)
app.include_router(chat_router)


@app.get("/health")
async def health():
    return {"status": "ok"}

# TODO step 9: /admin/usage, /admin/logs, /admin/cache/stats, /admin/providers/health
