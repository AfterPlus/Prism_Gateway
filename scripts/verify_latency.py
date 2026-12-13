"""Added latency: the same provider (alpha-small) called directly vs through the gateway, 200 sequential requests each.
Cache-off key (research) and a unique prompt every time, so each gateway request really reaches the provider."""
import json
import statistics
import time
import urllib.request
import uuid

N = 200
GATEWAY = ("http://127.0.0.1:8080/v1/chat/completions", "prism-sk-research-4d5e6f", "fast")
DIRECT = ("http://127.0.0.1:9001/v1/chat/completions", "mock-key-alpha", "alpha-small")


def once(target):
    url, key, model = target
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": f"latency probe {uuid.uuid4().hex}"}]}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()
    return (time.perf_counter() - t) * 1000


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * len(xs))) - 1)]


def run(name, target):
    for _ in range(10):  # warm-up, not counted
        once(target)
    xs = [once(target) for _ in range(N)]
    print(f"{name:<22} n={N}  p50={pct(xs, 50):6.1f} ms  p95={pct(xs, 95):6.1f} ms  p99={pct(xs, 99):6.1f} ms  mean={statistics.mean(xs):6.1f} ms")
    return xs


d = run("direct to mock", DIRECT)
g = run("through the gateway", GATEWAY)
print("\nadded by the gateway: "
      f"p50 +{pct(g, 50) - pct(d, 50):.1f} ms, p95 +{pct(g, 95) - pct(d, 95):.1f} ms, p99 +{pct(g, 99) - pct(d, 99):.1f} ms")
