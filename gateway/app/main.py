"""Prism gateway entrypoint. Build out per GUIDE.md steps 3-9."""
from fastapi import FastAPI

app = FastAPI(title="Prism LLM Gateway")


@app.get("/health")
async def health():
    return {"status": "ok"}

# TODO step 3: POST /v1/chat/completions
#   (auth -> allowlist -> rate limit -> budget -> route -> cache -> provider -> log)
# TODO step 9: /admin/usage, /admin/logs, /admin/cache/stats, /admin/providers/health
