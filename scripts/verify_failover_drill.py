"""Failover drill against the live gateway. Uses the research key (cache off) with a unique prompt each time."""
import json
import time
import urllib.request
import uuid

GW = "http://127.0.0.1:8080"
ALPHA = "http://127.0.0.1:9001"
ADMIN = {"Authorization": "Bearer change-me-admin-token"}


def mock(**cfg):
    urllib.request.urlopen(urllib.request.Request(ALPHA + "/admin/config", data=json.dumps(cfg).encode(), method="POST"), timeout=5).read()
    print(f"  [mock alpha set to {cfg}]")


def health():
    r = urllib.request.urlopen(urllib.request.Request(GW + "/admin/providers/health", headers=ADMIN), timeout=5)
    return {p["provider"]: p["state"] for p in json.loads(r.read())}


def ask(label):
    body = json.dumps({"model": "fast", "messages": [{"role": "user", "content": f"drill {uuid.uuid4().hex}"}]}).encode()
    req = urllib.request.Request(GW + "/v1/chat/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer prism-sk-research-4d5e6f"})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            h = {k.lower(): v for k, v in r.headers.items()}
            r.read()
            print(f"  {label:<26} HTTP {r.status}  served_by={h['x-prism-provider']:<18} fallback={h['x-prism-fallback']:<5} {1000*(time.perf_counter()-t):7.0f} ms")
    except urllib.error.HTTPError as e:
        print(f"  {label:<26} HTTP {e.code}  {1000*(time.perf_counter()-t):7.0f} ms  {e.read().decode()[:120]}")


try:
    print("1. baseline");           mock(mode="ok", fail_rate=0, latency_ms=0); time.sleep(11); ask("healthy"); print("  breaker:", health())
    print("\n2. alpha DOWN: retries, then fallback to beta; circuit opens after 3 failed requests")
    mock(mode="down")
    for i in range(1, 6):
        ask(f"alpha down, request {i}")
    print("  breaker:", health())
    print("\n3. alpha recovers: after the 10 s open window the circuit closes and alpha serves again")
    mock(mode="ok", fail_rate=0, latency_ms=0); time.sleep(11)
    ask("after recovery"); print("  breaker:", health())
    print("\n4. alpha SLOW (8000 ms > 5 s read timeout): timeout fires, client still gets an answer, never a hang")
    mock(mode="ok", latency_ms=8000)
    ask("alpha slow"); print("  breaker:", health())
    print("\n5. alpha FLAKY (30% failures): retries absorb it")
    mock(mode="ok", latency_ms=0, fail_rate=0.3); time.sleep(11)
    for i in range(1, 9):
        ask(f"flaky, request {i}")
    print("  breaker:", health())
finally:
    mock(mode="ok", fail_rate=0, latency_ms=0)
