# Prism Build Guide (step by step)

Derived from `Prism_LLM_Gateway_Build_and_Hosting_Plan.pdf` and the starter repo (`airtribe-projects/prism-capstone`, already copied into `data/`, `docs/`, `scripts/`). Each step ends with a **Check** you can show. Do them in order: correctness first, ML last.

**Stack:** Python 3.12, FastAPI, httpx, Postgres 16 + pgvector, Redis 7 (Lua), fastembed (bge-small, 384-dim), scikit-learn, React/Vite console, Docker Compose, Caddy, GitHub Actions, one DigitalOcean droplet.

**Request pipeline (fixed order):** key (401) -> allowlist (403) -> rate limit (429) -> budget (402) -> alias/auto resolve -> cache lookup -> provider call with retry/failover -> cost + log row.

**Prerequisites on this PC:** Docker Desktop (installed), Python 3.12+ (you have 3.14 on PATH; install 3.12 via `winget install Python.Python.3.12` or use `uv python install 3.12`, because some ML wheels lag on 3.14), Node 20+ (installed), Git. Optional: `winget install GnuWin32.Make` for `make`, otherwise run the commands inside each Makefile target directly.

---

## Part A: Build

### Step 0: Repo hygiene (10 min)
1. This folder already has the starter pack and scaffold. Your `origin` is `AfterPlus/Prism_Gateway`. Make sure it is **public** (the brief requires it).
2. `cp .env.example .env` and edit the values.
3. Commit the scaffold: `git add -A && git commit -m "Scaffold from starter pack"`, then `git push -u origin main`.
4. Set up a Python venv: `cd gateway && python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt`.

### Step 1: Infra up (the plan's step 1)
1. `python scripts/validate_pack.py` should pass.
2. `docker compose up -d` (Postgres+pgvector, Redis, mock alpha :9001, mock beta :9002).
3. Test the mocks:
   `curl -s localhost:9001/v1/chat/completions -H "Authorization: Bearer x" -H "Content-Type: application/json" -d "{\"model\":\"alpha-small\",\"messages\":[{\"role\":\"user\",\"content\":\"hello\"}]}"`

**Check:** all four containers healthy; both mocks answer.

### Step 2: Data model and loader
1. Add SQLAlchemy models + Alembic migration (`alembic init`, async env). Tables (see `docs/DATA_MODEL.md`):
   - `api_keys` (key_hash SHA-256 unique, team, monthly_budget_usd NUMERIC, rpm, tpm, allowlist, cache_enabled, cache_threshold, status, created_at)
   - `spend` (key_id, month, spent NUMERIC, reserved NUMERIC, PK key_id+month)
   - `request_logs` (all fields in DATA_MODEL "Request Log Entry", cost NUMERIC)
   - `cache_entries` (key_id, model, params_hash, prompt_hash, embedding `vector(384)`, response JSONB, hit_count, expires_at) + HNSW index
   - `model_prices`
   - `CREATE EXTENSION vector` in the first migration.
2. `app/cli.py` with `python -m app.cli seed`: upserts keys, pricing and config from `data/*.json`; safe to re-run. Keep key values and aliases unchanged.

**Check:** `alembic upgrade head`, seed twice, 4 keys in DB, prices match JSON.

### Step 3: Plain completions
1. `app/config.py` (pydantic-settings reading `.env`).
2. Provider adapter interface `complete()` / `stream()`, with an httpx implementation used for the mocks. Per-call connect/read timeouts.
3. `POST /v1/chat/completions`: auth via SHA-256 hash, alias resolution from `gateway_config.sample.json`, call provider, cost = `prompt_tokens*input_per_1m/1e6 + completion_tokens*output_per_1m/1e6` using `Decimal`, write `request_logs`, return OpenAI body plus `x-prism-provider`, `x-prism-cache`, `x-prism-fallback`, `x-prism-cost-usd`.
4. OpenAI-style error shapes (`docs/API_CONTRACT.md`). Unknown model -> 404.
5. Add the gateway service to `docker-compose.yml` (uncomment) and run migrations on start.

**Check:** `make smoke` non-streaming cases pass.

### Step 4: Streaming
1. `stream: true` -> open upstream with `httpx.AsyncClient.stream`, wait for the **first chunk**, then return `StreamingResponse(media_type="text/event-stream")` yielding chunks untouched. No gzip on this route.
2. Parse `usage` from the final chunk, compute cost, write the log in a `finally` (so client disconnects are still metered).
3. After the first token, upstream failure -> emit an SSE error event and end.

**Check:** `curl -N` shows tokens arriving one by one (mock paces ~20 ms/token), ends with `data: [DONE]`, and the log row has the cost.

### Step 5: Guards (graded: no over-admission)
1. Allowlist check (403 `model_not_allowed`).
2. Rate limit: Redis Lua sliding window per key, 60 s, atomic. **Fail closed** if Redis is down.
3. Budget: reserve then settle.
   - Reserve: `UPDATE spend SET reserved = reserved + :est WHERE key_id=:k AND month=:m AND spent + reserved + :est <= :budget`; 0 rows -> 402 `budget_exceeded`. `est` is based on `max_tokens`.
   - Settle: in the same transaction as the log insert, `reserved -= est, spent += real_cost`. Release on any failure.
4. Log rejected requests too (`rejected_auth`, `rejected_allowlist`, ...).
5. Money is `Decimal`/`NUMERIC`, never float.

**Check:** `make load` shows 0 over-admission and totals that reconcile; write the pytest concurrency test (200 simultaneous requests at a 10 rpm key -> exactly 10 pass). The budget-demo key (`prism-sk-budget-demo-0j1k2l`) allows one request then rejects with `budget_exceeded`.

### Step 6: Retries and failover
1. Attempt policy: timeouts, connection errors, 429, 5xx are retried (exponential backoff + jitter, 3 attempts from config), then next model in the fallback chain. 4xx are never retried. All fail -> 502 `upstream_error`.
2. Circuit breaker per provider: skip after N failures for a cooldown; expose state for `/admin/providers/health`.
3. Set `x-prism-fallback: true` and `fallback` in the log when a fallback served it.
4. Do not use LiteLLM; tenacity is OK.

**Check:** run traffic, then `curl -X POST localhost:9001/admin/config -d "{\"mode\":\"down\"}"`; requests move to beta with `x-prism-fallback: true`. Also try `latency_ms: 3000` (timeout fires, no hang) and `fail_rate: 0.3` (retries absorb it). Restore with `{"mode":"ok","fail_rate":0,"latency_ms":0}`.

### Step 7: Semantic cache
1. `app/embeddings.py`: fastembed `BAAI/bge-small-en-v1.5`, loaded once at startup, normalised vectors; run inference in a thread executor so it does not block the event loop.
2. Lookup order: exact hash (prompt + model + temperature + max_tokens), then pgvector query with `WHERE key_id=:k AND model=:m AND expires_at>now() ORDER BY embedding <=> :v LIMIT 1`; hit if cosine similarity >= the key's threshold (0.92 / 0.85).
3. Respect `semantic_cache.enabled` per key. Store on miss, TTL e.g. 24 h, bump `hit_count`.
4. Cache hit: cost 0, `x-prism-cache: hit`, replay as SSE if `stream: true`.
5. Tune thresholds on the pairs in `data/sample_requests.jsonl` (`req_cache_a1/a2`, `b1/b2`, near-miss `a3`: France vs Germany must **miss**). Record numbers in `VERIFICATION.md`.

**Check:** paraphrases hit, near-miss misses, same prompt from another key misses.

### Step 8: `auto` router
1. Write 150 to 200 labelled prompts of your own (`data/routing_train.jsonl`, fields `prompt`, `tier`), include traps (short-but-hard, long-but-trivial). Never train on `routing_eval.jsonl`.
2. Features: the embedding from step 7 + hand features (code block, maths symbols, "prove", "optimise", length).
3. scikit-learn LogisticRegression, saved with joblib. If the probability of "hard" is unsure (e.g. 0.35 to 0.65), choose `smart`.
4. Log tier, probability and reason in `route_reason`.
5. `app/routing/eval.py` prints each case, accuracy, and the length-only baseline (`make eval-routing`).

**Check:** beats the length-only baseline (about 60%); aim for 80%+; save output.

### Step 9: Admin API and console
1. Admin token header (`Authorization: Bearer $ADMIN_TOKEN`). Endpoints: `/admin/usage?key&from&to`, `/admin/logs?key&limit`, `/admin/cache/stats`, `/admin/providers/health`, `/admin/config` (optional passthrough).
2. Usage totals must equal the sum of `x-prism-cost-usd` headers.
3. Console: `npm create vite@latest console -- --template react-ts`, add Recharts. Three pages: usage by key, recent requests, cache hit rate. Build with `npm run build` into `console/dist`. During dev proxy `/admin` to `localhost:8080`.

**Check:** the load test client totals match `/admin/usage`.

### Step 10: Tests, README, report
1. pytest with testcontainers (real Postgres + Redis): cost maths, allowlist, rate window, cache hit/miss/tenant isolation, routing decisions, concurrency test.
2. README sections the brief lists: setup, API docs, architecture, routing and failover design, cache scoping, design decisions, known limitations, demo keys + reproduce steps.
3. Fill `VERIFICATION.md` with raw outputs: smoke, load (+ p50/p95/p99 and usage reconciliation), concurrency test, routing eval, cache pairs, failover drill, added latency (compare direct-to-mock vs through gateway).
4. Finish CI: unit tests, then compose up + migrate + seed + smoke test.

---

## Part B: Host on the internet (DigitalOcean)

### Step 11: Containerise
1. `gateway/Dockerfile` is multi-stage, bakes the embedding model in, copies `data/` (seed files) and runs as a non-root user. **Build it from the repo root** (it needs `data/`): `docker build -f gateway/Dockerfile -t prism-gateway .`. A root `.dockerignore` keeps `.env` and everything else out of the image.
2. Build the console: `cd console && npm ci && npm run build`.

### Step 12: Create the server
1. DigitalOcean Basic Droplet, Ubuntu 24.04, BLR1, 2 GiB / 1 vCPU ($12/mo), SSH key login only. If the embedding model plus load tests feel tight, use the 4 GiB size.
2. `ufw allow 22,80,443/tcp && ufw enable`; install Docker (`curl -fsSL https://get.docker.com | sh`).

### Step 13: Domain
Buy a cheap domain or use a free DuckDNS subdomain; add an A record to the droplet IP.

### Step 14: HTTPS and routing
`deploy/Caddyfile` is ready: `/v1/*` and `/admin/*` to the gateway with `flush_interval -1`, everything else serves the console. Only Caddy publishes 80/443.

### Step 15: Secrets
On the server only, create `.env` from `.env.example` with a strong `POSTGRES_PASSWORD`, `ADMIN_TOKEN`, your `DOMAIN` and `GH_OWNER`. Never commit it.

### Step 16: CI/CD
1. GitHub repo secrets: `SSH_HOST`, `SSH_USER`, `SSH_KEY`.
2. Extend `.github/workflows/ci.yml`: on push to main -> tests -> build image -> push to `ghcr.io/<owner>/prism-gateway` -> SSH: `docker compose -f deploy/docker-compose.prod.yml pull && ... up -d`, then run migrations + `python -m app.cli seed` in the gateway container.
3. Make the ghcr package public, or `docker login ghcr.io` on the server.

### Step 17: Verify
`python scripts/smoke_test.py --url https://<your-domain> --key prism-sk-search-1a2b3c --model fast`. Put the URL and demo keys in the README.

### Step 18: Protect the demo
Mocks only by default. If you add a real provider, give public demo keys tiny budgets. Nightly backup via cron: `docker exec postgres pg_dump -U prism prism | gzip > /backups/prism-$(date +%F).sql.gz`. Delete the droplet after grading.

---

## Part C: Demo video checklist (in order)
1. Streamed response arriving token by token
2. `auto` on a short-but-hard and a long-but-trivial prompt, showing the logged reason
3. Budget rejection with `prism-sk-budget-demo-0j1k2l`
4. Rate limit 429 with `prism-sk-free-7g8h9i` (10 rpm)
5. Cache hit on a reworded prompt (cost 0), then a miss for the same prompt on another key
6. Live failover: take alpha down, show `x-prism-fallback: true`
7. Console: usage by key, recent requests, cache hit rate

## Final deliverables checklist
- [ ] Public GitHub repo, working gateway + console
- [ ] README with all required sections, demo keys, live URL
- [ ] `VERIFICATION.md` with real outputs
- [ ] Explainer video
- [ ] CI green, droplet reachable over HTTPS

## Known limitations to list in the README
Router trained on a small self-labelled set; budget reservation uses `max_tokens` so a key near its limit may be refused slightly early; no provider switch after the first streamed token; rate limiter fails closed if Redis is down; single server is a single point of failure.

## Suggested pace
Steps 1-3: day 1. Steps 4-6: day 2. Steps 7-8: day 3. Step 9-10: day 4. Steps 11-18 + video: day 5.
