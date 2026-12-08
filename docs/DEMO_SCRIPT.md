# Demo video script (about 7 minutes)

Every command is run from the repo root. `demo.py` only uses the Python standard library, so any Python 3 works.
Short form used below: `demo` = `python scripts/demo.py`.

## Before you press record

1. Docker Desktop is running: `docker compose up -d` (postgres, redis, mock-alpha, mock-beta).
2. Gateway running in its own terminal: `cd gateway; .\.venv\Scripts\activate; uvicorn app.main:app --port 8080`.
   Wait for the "startup complete" line (the model loads first, about 10 s).
3. Console running: `cd console; npm run dev`, open http://localhost:5173, sign in with the admin token
   (`change-me-admin-token`), and leave the tab ready.
4. Clean slate: `demo reset` (clears rate limits, cache, spend, request log; both mock providers healthy).
5. Terminal font large, window wide (the `logs` table is about 110 columns).

Dry-run the whole thing once. After any run, `demo reset` again before the real take.

---

## Scene 1 - What it is and that it is alive (30 s)

```powershell
demo health
```

Expected: `gateway: {'status': 'ok'}`, `provider alpha: circuit closed`, `provider beta: circuit closed`.

Say: "Prism is an OpenAI-compatible gateway. One endpoint in front of two providers, with per-team keys, rate limits,
budgets, a semantic cache, failover and a smart router. Both providers are healthy; each has a circuit breaker."

## Scene 2 - A normal request and the headers (45 s)

```powershell
demo ask search fast @req_cache_a1
```

Expected: 200, `x-prism-provider: alpha/alpha-small`, `x-prism-cache: miss`, a cost header, a reply.

Say: "Standard chat-completions request using the search team's key. The model name `fast` is an alias, not a vendor model.
The response headers say which provider served it, whether it was cached and what it cost."

Then streaming:

```powershell
demo ask search fast "Write a short poem about queues" --stream
```

Expected: tokens appear one by one, "N chunks, about X ms apart".

Say: "Same endpoint with `stream: true`, delivered as server-sent events. Streaming responses do not carry the cost
header, because the cost is only known at the end; it lands in the request log."

## Scene 3 - Semantic cache (60 s)

```powershell
demo ask search fast @req_cache_a1
demo ask search fast @req_cache_a2
demo ask free fast @req_cache_a2
```

Expected:
- the first is a hit (exact repeat), `x-prism-provider: cache`, cost 0;
- the second is a different wording of the same question and is also a hit. This is the paraphrase hit the assignment asks for;
- the third (free key) is a miss: the cache is scoped per key, so one team never sees another team's answers.

Say: "Repeat: served from cache, no provider, zero cost. Paraphrase: different words, same meaning. I embed the prompt with
bge-small and look for the nearest stored one in pgvector; above the 0.92 similarity threshold it is a hit. And the cache
is scoped per tenant, so the free key misses."

## Scene 4 - Auto router (75 s)

```powershell
demo ask research auto @route_006
demo ask research auto @route_011
demo logs 4
cd gateway; python -m app.routing.eval; cd ..
```

Expected: route_006 (long but trivial) goes to `fast`, route_011 goes to `smart`. `logs` shows a `reason` column such as
`auto: smart (p_hard=0.99)`. The eval prints 19/20 = 95% against a 70% length-only baseline.

Say: "With model `auto`, a small classifier decides. It is logistic regression on the prompt embedding plus a few hand
features, trained on 159 labelled prompts. It sends easy prompts to the cheap model and hard ones to the strong one, and
logs why. On a held-out set it gets 95%, against 70% for the 'long prompt = hard' baseline. Only the research team's key
is allowed to use `auto`."

Avoid `route_007` (a known false escalation, listed in the README limitations).

## Scene 5 - Rate limiting (45 s)

```powershell
demo limits
demo burst free 12
```

Expected: 10 accepted, 2 rejected with `rate_limited` (the free key is 10 requests a minute). If you ran the Scene 3 free
request first, `demo limits` resets the counter, so the numbers come out clean.

Say: "The free key is allowed 10 requests a minute. The counter is a Lua script in Redis, so check-and-increment is
atomic, even with many gateway workers. The extra requests get a 429 and a Retry-After."

## Scene 6 - Budget (30 s)

```powershell
demo ask budget fast "hello"
demo ask budget fast "hello again"
```

Expected: 200, then `402  budget_exceeded: Monthly budget of $0.00001 exhausted for this key`.

Say: "This demo key has a budget of one hundred-thousandth of a dollar. The cost is reserved before the call and settled
after it, in exact decimal arithmetic. The second request is refused with a 402 and never reaches a provider."

## Scene 7 - Provider failover (90 s) - the key scene

```powershell
demo alpha down
demo ask research fast "failover one"
demo ask research fast "failover two"
demo ask research fast "failover three"
demo health
demo logs 4
demo alpha ok
```

Expected: every request returns 200 with `x-prism-provider: beta/beta-small` and `x-prism-fallback: true`.
The first ones take about 0.8 s (retries with backoff on alpha, then beta); after three failed requests the breaker opens
and `demo health` shows `provider alpha: circuit open`, and later requests are fast (about 40 ms) because alpha is skipped.
`logs` shows the `fb` column as `yes`.

Say: "I'm taking provider alpha down. The client never notices: Prism retries alpha with exponential backoff and jitter,
then falls back to beta, and says so in the headers. After three failed requests the circuit breaker opens, so Prism
stops wasting time on alpha. The breaker closes again by itself after ten seconds. I'm bringing alpha back."

Optional, if time allows:

```powershell
demo alpha flaky      # 30% of alpha calls fail: retries hide it, every request is still 200
demo alpha slow       # one request takes about 16 s (3 attempts x 5 s timeout) before the fallback
demo alpha ok
```

Wait 10 seconds after `alpha ok` so the breaker closes before the next scene.

## Scene 8 - The console (60 s)

Switch to the browser tab at http://localhost:5173 (it polls every 5 s).

Show: usage per team and model with exact cost, the recent-requests table (cache hits, fallbacks, the auto-route
reasons), and the cache hit rate.

Say: "The console reads the admin API, protected by a bearer token. Usage and cost per team, the request log with which
provider served each call, whether it fell back, and why the router chose a model, and the cache hit rate."

## Scene 9 - Proof it holds up (45 s)

```powershell
demo limits
make smoke
```

Expected: the smoke test ends with all checks passed (17/17; one soft warning is documented in VERIFICATION.md).
Mention `make load` and the load-test results in VERIFICATION.md rather than running it live (it takes longer), and that
CI runs the tests, the smoke test, the console build and the Docker image checks on every push.

Say: "29 automated tests run against real Postgres and Redis, plus an end-to-end smoke test and a load test whose spend
reconciles to the cent. Everything is in VERIFICATION.md, and the README explains the design and its known limits."

## Close (15 s)

"Prism: one OpenAI-compatible endpoint with per-team keys, atomic rate limits, budgets, a semantic cache, automatic
failover with circuit breaking, and a learned router. Thanks for watching."

---

## Gotchas

- Failover needs at least three failing requests before `demo health` shows the circuit as open.
- The budget demo key allows exactly one request; `demo reset` gives it back.
- The free key's rate limit is per minute; run `demo limits` before the burst and before any load or smoke test.
- If the console shows 502s, the gateway is not running. If it shows 401, the admin token was mistyped.
- If a command prints a connection error, check Docker Desktop and that the gateway terminal is still up.
- Total length is about 7 minutes; scenes 6 and 9 are the easiest to trim.
