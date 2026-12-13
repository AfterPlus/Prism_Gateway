# Prism LLM Gateway

An OpenAI-compatible gateway that sits between applications and LLM providers. Each team gets a virtual key with its own **allowlist, rate limit and monthly budget**. Every request is metered to the cent, **retried and failed over** when a provider misbehaves, **answered from a semantic cache** when a similar question was asked before, and, if the caller asks for `model: "auto"`, **routed to a cheap or a strong model** by a small classifier. A web console shows spend, requests, cache hit rate and provider health.

**Stack:** Python 3.12, FastAPI, SQLAlchemy 2 (async) + Alembic, PostgreSQL 16 + pgvector, Redis 7 (Lua), fastembed, scikit-learn, React + Vite + Recharts, Docker Compose.

**Running it:** the whole stack runs locally in a few commands, see [Setup](#1-setup); no real LLM API key is needed. **Demo:** a short walkthrough video is in [docs/prism_demo.mp4](docs/prism_demo.mp4). **Evidence:** every claim below is backed by raw output in [VERIFICATION.md](VERIFICATION.md), and CI builds and tests everything on every push.

---

## 1. Setup

Prerequisites: Docker Desktop, Python 3.12, Node 20+.

```bash
cp .env.example .env                 # PowerShell: Copy-Item .env.example .env
docker compose up -d                 # Postgres+pgvector, Redis, two mock providers (:9001, :9002)

cd gateway
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head                 # create the schema
python -m app.cli seed               # demo keys, prices, aliases, providers (safe to re-run)
uvicorn app.main:app --port 8080     # first start downloads the ~130 MB embedding model
```

Console (second terminal): `cd console && npm install && npm run dev`, then open <http://localhost:5173> and sign in with `ADMIN_TOKEN` from `.env` (default `change-me-admin-token`; **change it for any real deployment**). `npm run build` writes the static site to `console/dist`.

**Container image (optional).** The gateway also ships as a Docker image: `docker build -f gateway/Dockerfile -t prism-gateway .` (build from the repo root, the image includes `data/`). It bakes in the embedding model so it starts without internet access, runs as a non-root user, and contains no `.env`. `deploy/docker-compose.prod.yml` and `deploy/Caddyfile` describe a single-server deployment with HTTPS; the stack was exercised locally (migrate, seed, smoke test and a failover, all passing) but never on a public server.

Handy targets: `make up | migrate | seed | test | smoke | load | eval-routing`. The mock providers are tiny local servers that imitate two vendors, so no real API key or spend is needed.

## 2. Demo keys

| Team | Key | Budget / month | Rate limit | Models | Semantic cache |
|---|---|---|---|---|---|
| search | `prism-sk-search-1a2b3c` | $50 | 60 rpm | `fast` | on, threshold 0.92 |
| research | `prism-sk-research-4d5e6f` | $500 | 300 rpm | `fast` `smart` `auto` | off |
| free-tier | `prism-sk-free-7g8h9i` | $5 | 10 rpm | `fast` | on, threshold 0.85 |
| budget-demo | `prism-sk-budget-demo-0j1k2l` | $0.00001 | 60 rpm | `fast` | off |

These are public sample keys for the mock providers. Real keys are never stored: only a SHA-256 hash and a short prefix.

**Reproduce the demo** (bash/Git Bash; in PowerShell use `curl.exe` and escape the inner quotes):

```bash
ask() { curl -si localhost:8080/v1/chat/completions -H "Authorization: Bearer $1" -H "Content-Type: application/json" \
        -d "{\"model\":\"$2\",\"messages\":[{\"role\":\"user\",\"content\":\"$3\"}]}" | grep -iE "^HTTP|x-prism"; }

ask prism-sk-search-1a2b3c fast "How do I reset my password on the dashboard?"            # x-prism-cache: miss
ask prism-sk-search-1a2b3c fast "What are the steps to reset my dashboard password?"      # x-prism-cache: hit, cost 0
ask prism-sk-research-4d5e6f auto "What is the capital of Japan?"                        # served by alpha-small (fast)
ask prism-sk-research-4d5e6f auto "Design a job scheduler with at-least-once execution"  # served by alpha-large (smart)
ask prism-sk-budget-demo-0j1k2l fast "hello"; ask prism-sk-budget-demo-0j1k2l fast "again"   # 200, then 402 budget_exceeded (once per month; see below)

curl -X POST localhost:9001/admin/config -d '{"mode":"down"}'     # take provider alpha down
ask prism-sk-research-4d5e6f fast "failover demo"                  # x-prism-fallback: true, served by beta
curl -X POST localhost:9001/admin/config -d '{"mode":"ok","fail_rate":0,"latency_ms":0}'   # restore
```

The `budget-demo` key can afford exactly one request a month. To run that step again, reset its counter: `docker compose exec postgres psql -U prism -d prism -c "DELETE FROM spend WHERE key_id=(SELECT id FROM api_keys WHERE team='budget-demo')"`.

Automated checks: `python scripts/smoke_test.py --url http://localhost:8080 --key prism-sk-search-1a2b3c`, `make load`, and `make test` (29 tests against real Postgres and Redis in throwaway containers).

## 3. API

### `POST /v1/chat/completions` (OpenAI-compatible)
`Authorization: Bearer <virtual key>`; body `{"model": "fast" | "smart" | "auto" | <model name>, "messages": [...], "stream": false, "temperature": ..., "max_tokens": ...}`. The response body is the standard OpenAI shape, with these headers:

| Header | Meaning |
|---|---|
| `x-prism-provider` | who served it, e.g. `alpha/alpha-small`, or `cache` for a cache hit |
| `x-prism-cache` | `hit` or `miss` |
| `x-prism-fallback` | `true` only when a fallback provider answered |
| `x-prism-cost-usd` | exact cost as a decimal string (`0` for a cache hit) |
| `x-prism-request-id` | id of the matching row in the request log |

With `"stream": true` the response is Server-Sent Events, passed through line by line.

**Errors** use one JSON shape, `{"error": {"message", "type", "code"}}`:

| Status | `type` | When |
|---|---|---|
| 400 | `invalid_request_error` | bad JSON, missing `model`/`messages`, or the provider rejected the request |
| 401 | `authentication_error` | missing, unknown or disabled key |
| 402 | `budget_exceeded` | the monthly budget cannot cover this request |
| 403 | `model_not_allowed` | model not in the key's allowlist |
| 404 | `not_found_error` | unknown model or alias |
| 429 | `rate_limit_exceeded` | over the key's requests per minute |
| 502 | `upstream_error` | every provider in the chain failed |
| 503 | `rate_limiter_unavailable` | Redis is unreachable; the limiter fails closed |

### Admin API (`Authorization: Bearer <ADMIN_TOKEN>`, constant-time comparison)
| Endpoint | Returns |
|---|---|
| `GET /admin/usage?key=&from=&to=` | requests, tokens and cost per team (money as exact strings) |
| `GET /admin/logs?key=&limit=` | newest requests with status, cache, fallback, retries, latency, `route_reason` |
| `GET /admin/cache/stats` | hits, misses and hit rate per team |
| `GET /admin/providers/health` | circuit state (`closed` / `open`) per provider |

`GET /health` is unauthenticated.

## 4. Architecture

```
client ──► /v1/chat/completions
             1. authenticate key (SHA-256 lookup)                       401
             2. validate body, check model allowlist                    400 / 403
             3. rate limit  (Redis, one atomic Lua script)              429
             4. resolve alias; for "auto", classify the prompt          404
             5. reserve budget (one conditional UPDATE)                 402
             6. semantic cache lookup (pgvector)  ── hit ─► cost 0, log, return
             7. provider call: retries + backoff + circuit breaker + fallback chain      502
             8. cost from provider-reported usage × price table (Decimal)
             9. settle spend, write the request log (same transaction), store in cache, return
console (React) ──► /admin/*  ──► reads the same tables
```

| Component | Role |
|---|---|
| PostgreSQL + pgvector | keys, spend, request logs, prices, aliases, cache entries (`vector(384)` with an HNSW index) |
| Redis | sliding-window rate limits |
| `app/chat.py` | the request pipeline above |
| `app/guards.py` | rate limit and budget reserve/release |
| `app/failover.py`, `breaker.py`, `providers.py` | retries, circuit breaker, provider adapter |
| `app/cache.py`, `embeddings.py` | semantic cache, `BAAI/bge-small-en-v1.5` embeddings |
| `app/routing/` | features, training, classifier and evaluation for `auto` |
| `app/admin.py`, `console/` | admin API and the web console |

## 5. Routing and failover design

**Failover.** An alias is an ordered chain, for example `fast` = `alpha-small` then `beta-small`. Each provider gets up to 3 attempts with exponential backoff (200 ms × 2ⁿ plus up to 100 ms jitter) and a 5 s read timeout. A client error (4xx other than 429) is **not** retried and does not count against the provider: the request is bad, so it returns `400`. Three failed requests in a row open that provider's **circuit for 10 s**, during which it is skipped at no cost; the next request after that probes it again. If every provider fails, the client gets a clean `502`, never a hang.

**Auto routing.** For `model: "auto"` the prompt is turned into its 384-number embedding plus 7 hand-made signals (length, code block, maths words, design words, reasoning words, coding words, symbols). A logistic regression trained on 159 labelled prompts gives the probability that the prompt is hard. Under 0.35 it goes to `fast`; **anything else goes to `smart`**, so uncertainty resolves towards the better model. The decision and its probability are stored in `route_reason` (for example `auto: smart (p_hard=0.99)`). On 20 held-out prompts it scores **19/20 (95%) against 70% for a length-only baseline**, including the short-but-hard and long-but-trivial traps; the one miss is a false escalation (see [VERIFICATION.md](VERIFICATION.md#4-routing-eval-accuracy-vs-length-only-baseline-per-case-explain-misses)).

## 6. Cache scoping

A cached answer is reused only when **all** of these match: the **same key** (teams never see each other's answers), the **same model**, the **same `temperature` and `max_tokens`**, and the entry has not expired (24 h). Within that scope the lookup tries an exact prompt hash first, then the nearest embedding, and counts it a hit when cosine similarity is at least the key's threshold (0.92 for `search`, 0.85 for `free-tier`; a key can switch the cache off). A hit costs $0, skips the provider and is logged as `cache_hit`. The threshold is a precision/recall trade-off, measured on the sample pairs: a paraphrase scores 0.98, an unrelated-intent near-miss ("reset password" vs "reset two-factor") scores 0.85, so 0.92 never served the wrong answer in the tests but also missed one legitimate paraphrase at 0.87.

## 7. Design decisions

- **Rate limiting in one Lua script.** Check-then-write from Python races under concurrency; a Lua script runs atomically in Redis and uses Redis's own clock. 200 simultaneous requests at a 10 rpm key admit exactly 10.
- **Budget by reserve and settle.** Admission is a single conditional `UPDATE … WHERE spent + reserved + estimate <= budget`, so concurrent requests cannot overspend; the reservation is replaced by the real cost in the same transaction as the log row.
- **Money is `Decimal` / `NUMERIC(20,10)` end to end**, and travels as strings, so the usage API equals the sum of the `x-prism-cost-usd` headers exactly.
- **One database for everything.** pgvector keeps the cache in Postgres next to the data it scopes by, instead of a separate vector store to run.
- **A small, explainable router.** Logistic regression on embeddings is fast, needs little data and returns a probability, which is what lets uncertain prompts go to the stronger model.
- **Streaming sends headers only after the first upstream line arrives**, so a provider that fails before producing anything can still be failed over; logging runs in a shielded task so a disconnecting client cannot lose the cost record.
- **Fail closed.** If Redis cannot be reached the rate limiter rejects the request instead of letting everything through.

## 8. Known limitations

The full list, with measurements, is in [VERIFICATION.md](VERIFICATION.md#8-known-limitations). The main ones:

- **Streaming is the simple path:** it skips the semantic cache, and failover works only before the first byte, with no retries or circuit breaker.
- **Budget estimate:** with no `max_tokens` the completion is estimated at 8 tokens, so a request can overshoot the budget slightly; an aborted stream is logged at zero cost.
- **`tokens_per_minute` is stored but not enforced**, only requests per minute.
- **A hanging provider costs 15.8 s** before the fallback answers (3 retries × 5 s timeout).
- **The circuit breaker is in process memory**, so it resets on restart and is not shared between replicas.
- **Not deployed publicly.** The Caddy/HTTPS and production compose files have not run on a real server, and the console's built files (`console/dist`) are not yet shipped with it.
- **Only mock providers are integrated**; latency and cost numbers describe the gateway, not real models. The gateway adds about 31 ms at p50 on this machine.
- **Only the `research` key may use `auto`** in the demo data.

## 9. Repository layout

```
gateway/app/     the gateway (chat, guards, failover, cache, routing/, admin)
gateway/alembic/ database migrations
console/         React admin console
data/            seed keys, prices, aliases, routing training and eval sets, sample requests
scripts/         mock providers, smoke and load tests, verification scripts
tests/           pytest suite (real Postgres + Redis via testcontainers)
deploy/          Caddy and production compose files
docs/            problem statement, API contract, data model, demo video
VERIFICATION.md  raw evidence for every claim
```
