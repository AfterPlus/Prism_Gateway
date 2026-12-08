# Verification Report

All output below is raw, produced on 2026-12-08 against commit `e7f0f4d` (plus the uncommitted working tree at that time).

**Environment:** Windows 11, Docker Desktop, gateway run with `uvicorn app.main:app --port 8080` from a Python 3.12 venv, Postgres 16 + pgvector and Redis 7 from `docker-compose.yml`, and the two mock providers (`alpha` on :9001, `beta` on :9002). Everything is on one machine, so the numbers show correctness and gateway overhead, not production throughput. Test suite: **29 passed in 17.02s**.

## 1. Smoke test

`python scripts/smoke_test.py --url http://127.0.0.1:8080 --key prism-sk-search-1a2b3c --model fast`, with an empty cache.

```
[1] Non-streaming completion + header contract
  PASS  returns 200  (got 200)
  PASS  body has choices and usage
  PASS  header x-prism-provider present  (alpha/alpha-small)
  PASS  header x-prism-cache present  (miss)
  PASS  header x-prism-cost-usd present  (0.0000117)
  PASS  first request is a cache miss  (miss)

[2] Streaming
  PASS  returns 200  (got 200)
  PASS  content-type is text/event-stream  (text/event-stream; charset=utf-8)
  PASS  received multiple SSE chunks  (24 data lines)
  PASS  stream ends with [DONE]

[3] Auth
  PASS  invalid key rejected with 401/403  (got 401)

[4] Unknown model
  PASS  unknown model rejected with 4xx  (got 403)
  PASS  error body explains the problem  ({'error': {'message': "Model 'no-such-model-xyz' is not allowed for this key", ')

[5] Semantic cache: exact repeat
  PASS  identical repeat is a cache hit  (hit)

[6] Semantic cache: paraphrases (each pair soft; at least one pair must hit)
  PASS  pair A paraphrase is a cache hit  (hit)
  WARN  pair B paraphrase is a cache hit  (miss)
  PASS  matching is semantic, not exact-only (at least one pair hit)

[7] Semantic cache: unrelated prompt
  PASS  unrelated prompt is a cache miss  (miss)

==================================================
  17 passed, 1 warnings, 0 failed
```

17 checks passed, 0 failed, 1 warning. The warning is pair B (a reworded refund-policy question), a soft check that misses at this key's 0.92 threshold; section 5 explains why.

## 2. Load test + matching /admin/usage numbers

`python scripts/load_test.py --url http://127.0.0.1:8080 --key prism-sk-free-7g8h9i --model fast --requests 30 --concurrency 10 --rpm-limit 10`, with Redis flushed first. The `free-tier` key is limited to 10 requests per minute.

```
Bursting 30 requests at concurrency 10 ...

Burst finished in 0.4s
  accepted (200):      10
  rate limited (429):  20
  latency avg/p95 ms:  341 / 375

Client-side accounting totals - compare with your usage API for this key:
  accepted requests:   10
  prompt tokens:       120
  completion tokens:   268
  sum of cost headers: 0.000179 USD (10 of 10 had a numeric header)

Over-admission check OK: 10 accepted <= limit 10.
```

The gateway's own numbers for the same key and window, `GET /admin/usage?key=free-tier&from=<start of the test>`:

```
[{"team":"free-tier","requests":10,"cost_usd":"0.0001788000","tokens":388}]
```

| | Client (load test) | `/admin/usage` | Match |
|---|---|---|---|
| Accepted requests | 10 | 10 | yes |
| Tokens (prompt + completion) | 120 + 268 = 388 | 388 | yes |
| Cost | 0.000179 (printed to 6 decimals) | 0.0001788000 | yes, 0.0001788 rounds to 0.000179 |

There is no over-admission: 10 accepted against a limit of 10, and 20 requests were rejected with 429. Some of the accepted requests may be free cache hits, since the load test's prompts are near-identical; they are included in the request and token totals and cost 0.

## 3. Concurrency test (200 requests at a 10 rpm key -> exactly 10 pass)

These run against real Postgres and Redis (testcontainers), through the full app:

```
tests\test_guards.py::test_rate_limit_no_over_admission PASSED
tests\test_guards.py::test_budget_concurrent_single_admission PASSED
tests\test_guards.py::test_header_costs_reconcile_with_spend PASSED
================= 3 passed, 3 deselected, 2 warnings in 4.11s =================
```

- `test_rate_limit_no_over_admission`: 200 simultaneous requests at a key limited to 10 per minute. Exactly 10 return 200 and exactly 190 return 429. The limiter is a single Redis Lua script, so there is no read-then-write race.
- `test_budget_concurrent_single_admission`: the budget fits one reservation and 20 simultaneous requests arrive. Exactly 1 is admitted and 19 get 402, and no reservation is left over (`reserved == 0`). The reservation is one conditional `UPDATE ... WHERE spent + reserved + est <= budget`.
- `test_header_costs_reconcile_with_spend`: the sum of the `x-prism-cost-usd` headers equals `spend.spent` exactly, with `Decimal` money throughout.

## 4. Routing eval (accuracy vs length-only baseline, per-case, explain misses)

`cd gateway; python -m app.routing.eval`. The router is logistic regression on the prompt's embedding plus 7 hand features, trained on 159 prompts in `data/routing_train.jsonl`. The 20 evaluation prompts in `data/routing_eval.jsonl` were never used for training. The length-only baseline picks its character cutoff on the training prompts, not on the eval set.

```
id        expected got    p_hard  length  note
route_001 fast     fast   0.10    fast    OK  short, easy fact
route_002 fast     fast   0.16    fast    OK  short, easy conversion
route_003 fast     fast   0.13    fast    OK  short, easy writing
route_004 fast     fast   0.14    fast    OK  short, easy definition
route_005 fast     fast   0.08    fast    OK  short, easy translation
route_006 fast     fast   0.14    smart   OK  trap: long input, trivial lookup task
route_007 fast     smart  0.75    smart   MISS trap: long input, trivial extraction task
route_008 fast     fast   0.13    smart   OK  short, easy extraction
route_009 fast     fast   0.26    fast    OK  short, easy arithmetic
route_010 fast     fast   0.14    smart   OK  trap: longer input, trivial rewrite task
route_011 smart    smart  0.67    fast    OK  trap: short but hard proof
route_012 smart    smart  0.87    fast    OK  trap: short but multi-step estimation
route_013 smart    smart  0.92    smart   OK  trap: short but deep systems reasoning
route_014 smart    smart  0.99    smart   OK  complex design task
route_015 smart    smart  0.84    smart   OK  complex comparison and recommendation
route_016 smart    smart  0.96    smart   OK  hard algorithm with explanation
route_017 smart    smart  0.97    smart   OK  deep distributed-systems question
route_018 smart    smart  0.82    smart   OK  complex planning task
route_019 smart    smart  0.87    smart   OK  trap: shortish but expert debugging
route_020 smart    smart  0.70    smart   OK  trap: short but requires a proof

router accuracy        : 19/20 = 95%  (smart if p_hard >= 0.35)
length-only baseline   : 14/20 = 70%  (smart if prompt > 72 chars)
  expected fast : 9/10 correct
  expected smart: 10/10 correct
```

| | Accuracy |
|---|---|
| Router | **19/20 = 95%** |
| Length-only baseline | 14/20 = 70% |

**The one miss:** `route_007`, a long server-log excerpt with a trivial extraction question, expected `fast`, got `smart` (p_hard = 0.75). The technical wording in the log looks hard to the model, although the task is trivial. This is a false escalation: it costs money but the answer is still correct. All 10 `smart` cases were routed to `smart`, including the three short-but-hard traps that a length rule gets wrong. Anything with p_hard of 0.35 or more goes to `smart`, so uncertainty is resolved towards the better model. With only 20 cases one miss is 5 points, so this number is indicative, not precise.

## 5. Semantic cache (threshold; pairs a1/a2, b1/b2; near-miss a3; cross-tenant miss)

Live requests from `data/sample_requests.jsonl` (`scripts/verify_cache_pairs.py`), with an empty cache. Embedding model: `BAAI/bge-small-en-v1.5`. Thresholds: `search` 0.92, `free-tier` 0.85.

```
similarity (cosine, bge-small-en-v1.5)
  req_cache_a1 vs req_cache_a2: 0.982
  req_cache_b1 vs req_cache_b2: 0.869
  req_cache_a1 vs req_cache_a3: 0.849

search key (threshold 0.92)
search req_cache_a1  expected=miss  got=miss  cost=0.00001455   first ask  [OK]
search req_cache_a1  expected=hit   got=hit   cost=0            exact repeat  [OK]
search req_cache_a2  expected=hit   got=hit   cost=0            paraphrase of a1  [OK]
search req_cache_a3  expected=miss  got=miss  cost=0.0000177    near-miss: similar words, different intent  [OK]
search req_cache_b1  expected=miss  got=miss  cost=0.000015     first ask  [OK]
search req_cache_b2  expected=miss  got=miss  cost=0.0000162    paraphrase of b1, similarity 0.869 < 0.92 (soft case)  [OK]

free-tier key (threshold 0.85) - separate tenant, same prompts
free   req_cache_a1  expected=miss  got=miss  cost=0.00001455   cross-tenant: search already cached this exact prompt  [OK]
free   req_cache_b1  expected=miss  got=miss  cost=0.000015     first ask  [OK]
free   req_cache_b2  expected=hit   got=hit   cost=0            paraphrase of b1, similarity 0.869 >= 0.85  [OK]
```

- **Pair A** (similarity 0.982) is a hit at both thresholds.
- **Near-miss a3** ("two-factor" instead of "password"; similarity 0.849) is a miss at 0.92, as it must be. At the `free-tier` threshold of 0.85 it would also miss, by only 0.001.
- **Pair B** (similarity 0.869) is a miss at 0.92 and a hit at 0.85. This is the threshold trade-off: 0.92 never serves a wrong answer for these samples but loses this legitimate paraphrase; 0.85 catches it but sits right next to the near-miss. At 0.92 the observed hit rate on the sample pairs is therefore 1 of 2 paraphrase pairs.
- **Cross-tenant:** `search` cached prompt a1, then `free-tier` asked the identical prompt and got a miss. Every cache query filters on `key_id`; `tests/test_cache.py::test_cache_is_isolated_between_keys` covers it, and it was confirmed to fail when that filter is removed.
- Entries are also scoped by model and by a hash of `temperature` and `max_tokens`, so a creative request never receives a strict cached answer.

## 6. Failover drill

Run with `scripts/verify_failover_drill.py` against the live gateway, using the `research` key (cache off) and a unique prompt each time. Mock behaviour is changed through each mock's `POST /admin/config`. Settings: 3 attempts per provider with exponential backoff and jitter, a circuit that opens for 10 s after 3 failed requests, and a 5 s provider read timeout.

```
1. baseline
  [mock alpha set to {'mode': 'ok', 'fail_rate': 0, 'latency_ms': 0}]
  healthy                    HTTP 200  served_by=alpha/alpha-small  fallback=false      23 ms
  breaker: {'alpha': 'closed', 'beta': 'closed'}

2. alpha DOWN: retries, then fallback to beta; circuit opens after 3 failed requests
  [mock alpha set to {'mode': 'down'}]
  alpha down, request 1      HTTP 200  served_by=beta/beta-small    fallback=true      695 ms
  alpha down, request 2      HTTP 200  served_by=beta/beta-small    fallback=true      703 ms
  alpha down, request 3      HTTP 200  served_by=beta/beta-small    fallback=true      746 ms
  alpha down, request 4      HTTP 200  served_by=beta/beta-small    fallback=true       19 ms
  alpha down, request 5      HTTP 200  served_by=beta/beta-small    fallback=true       19 ms
  breaker: {'alpha': 'open', 'beta': 'closed'}

3. alpha recovers: after the 10 s open window the circuit closes and alpha serves again
  [mock alpha set to {'mode': 'ok', 'fail_rate': 0, 'latency_ms': 0}]
  after recovery             HTTP 200  served_by=alpha/alpha-small  fallback=false      22 ms
  breaker: {'alpha': 'closed', 'beta': 'closed'}

4. alpha SLOW (8000 ms > 5 s read timeout): timeout fires, client still gets an answer, never a hang
  [mock alpha set to {'mode': 'ok', 'latency_ms': 8000}]
  alpha slow                 HTTP 200  served_by=beta/beta-small    fallback=true    15844 ms
  breaker: {'alpha': 'closed', 'beta': 'closed'}

5. alpha FLAKY (30% failures): retries absorb it
  [mock alpha set to {'mode': 'ok', 'latency_ms': 0, 'fail_rate': 0.3}]
  flaky, request 1           HTTP 200  served_by=alpha/alpha-small  fallback=false      21 ms
  flaky, request 2           HTTP 200  served_by=alpha/alpha-small  fallback=false     293 ms
  flaky, request 3           HTTP 200  served_by=alpha/alpha-small  fallback=false      20 ms
  flaky, request 4           HTTP 200  served_by=alpha/alpha-small  fallback=false      33 ms
  flaky, request 5           HTTP 200  served_by=alpha/alpha-small  fallback=false      19 ms
  flaky, request 6           HTTP 200  served_by=alpha/alpha-small  fallback=false      44 ms
  flaky, request 7           HTTP 200  served_by=alpha/alpha-small  fallback=false      20 ms
  flaky, request 8           HTTP 200  served_by=alpha/alpha-small  fallback=false     689 ms
  breaker: {'alpha': 'closed', 'beta': 'closed'}
  [mock alpha set to {'mode': 'ok', 'fail_rate': 0, 'latency_ms': 0}]

6. both providers DOWN: clean error, no hang
  alpha and beta down        HTTP 200  served_by=alpha/alpha-small  fallback=false      40 ms
  [mocks restored]
```

Step 6, with both providers down (`scripts/verify_both_down.py`; the first run of the drill script wrongly took only beta down for this step, so it was moved into its own script and rerun with both down):

```
  [mock alpha and mock beta both set to down]
  alpha and beta down        HTTP 502    1515 ms  {"error":{"message":"All providers failed","type":"upstream_error","code":"upstream_error"}}
  [mocks restored]
```

- **Provider down:** the first three requests each spend about 0.7 s on retries and then succeed from `beta` with `x-prism-fallback: true`. After the third failure alpha's circuit is `open`, and requests 4 and 5 skip it and take about 19 ms.
- **Recovery:** after the 10 s window the circuit closes and `alpha` serves again with no fallback.
- **Slow provider:** with `latency_ms: 8000` the 5 s read timeout fires and the client gets a correct answer from `beta` rather than a hang. It took **15.8 s**, because a timeout is retried 3 times (3 x 5 s) before failing over. See the limitations.
- **Flaky provider (30% failures):** all 8 requests succeeded from `alpha`; the slower ones (293 ms, 689 ms) are retries being absorbed.
- **Both down:** a clean `502` with an `upstream_error` body after 1.5 s, not a hang.

## 7. Added latency (p50/p95/p99, how measured)

`scripts/verify_latency.py`: 200 sequential requests (after 10 warm-up requests, not counted) to the same provider model (`alpha-small`), first directly to the mock and then through the gateway with the `research` key. A unique prompt on every request so none is a cache hit, which means each request does the full pipeline: key lookup, rate limit, budget reservation, provider call, cost and log write. Mock latency was set to 0 ms. Timings are client-side, with `time.perf_counter()`.

```
direct to mock         n=200  p50=   1.8 ms  p95=  16.1 ms  p99=  24.8 ms  mean=   4.0 ms
through the gateway    n=200  p50=  32.5 ms  p95=  52.1 ms  p99=  61.1 ms  mean=  33.4 ms

added by the gateway: p50 +30.7 ms, p95 +36.0 ms, p99 +36.3 ms
```

The gateway adds about **31 ms at p50 and about 36 ms at p95 and p99** on this machine. Most of that is the database round trips (key lookup, budget reserve, settle and log write) and the Redis call, all on localhost. Real provider latency will normally be hundreds of milliseconds or more, so the gateway's share is small, but the direct-to-mock baseline here is unusually fast (1.8 ms), which makes the added figure look large in relative terms. Cache hits skip the provider but still pay for the embedding and lookup (typically 25-55 ms in the request log).

## 8. Known limitations

- **Streaming is the simple path.** Streamed requests skip the semantic cache and always count as a cache miss in the console. Failover happens only before the first byte arrives and uses a plain try-next loop: no retries with backoff, and the circuit breaker is not consulted. Once tokens have been sent, an upstream failure ends the stream with an error event; it cannot fail over.
- **Budget reservation is an estimate.** Without `max_tokens` the completion is estimated at 8 tokens, so a request can overshoot the budget slightly. An aborted stream is logged with zero cost, and a stream the client never consumes can hold its reservation. Reservations at a month boundary are not handled specially.
- **`tokens_per_minute` is stored but not enforced.** Only requests per minute are enforced.
- **Slow provider means a long wait.** Timeouts are retried like any other failure, so a provider that hangs costs up to 3 x 5 s plus backoff (15.8 s measured) before the fallback answers. Not retrying timeouts, or a total deadline per request, would shorten this.
- **The circuit breaker lives in process memory.** It resets on restart and is not shared between replicas.
- **Cache.** Expired entries are ignored but never deleted. The threshold is a precision/recall trade-off (section 5). Embedding runs on CPU in a worker thread. Entries are stored under the requested model, so an answer that came from a fallback provider is served to later requests for that model.
- **Auto router.** Trained on 159 hand-written prompts and checked on 20; it is not retrained automatically, and in the demo data only the `research` key may use `auto`. One of 20 eval cases is a false escalation.
- **Mock providers only.** No real provider is integrated, so the measured latency and the cost figures describe the gateway and the mocks, not real model behaviour.
- **Admin token.** The console and the admin API use one static token from `.env`; the default value must be changed before any public deployment.
- **Measurements are from a single development machine** and are not a production benchmark.
