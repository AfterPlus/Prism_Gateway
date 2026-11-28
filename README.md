# Prism LLM Gateway

OpenAI-compatible gateway: keys, rate limits, budgets, failover, smart routing, semantic cache, cost metering.

**Status:** scaffold. Follow [GUIDE.md](GUIDE.md) step by step.

Quick start:

```bash
cp .env.example .env
docker compose up -d
python scripts/validate_pack.py
```

TODO (step 10): setup, API docs, architecture, routing and failover design, cache scoping, design decisions, known limitations, demo keys, live URL.
