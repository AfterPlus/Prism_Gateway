#!/usr/bin/env python3
"""Short, readable commands for the demo video. Standard library only. Run from the repo root.

  python scripts/demo.py health
  python scripts/demo.py ask search fast "What is a message queue?"
  python scripts/demo.py ask search fast @req_cache_a1            # @id loads a prompt from data/*.jsonl
  python scripts/demo.py ask search fast "Write a long poem" --stream
  python scripts/demo.py burst free 12                            # 12 quick requests at the 10 rpm key
  python scripts/demo.py logs 6                                   # newest requests, with the routing reason
  python scripts/demo.py alpha down | ok | flaky | slow           # control the mock provider alpha
  python scripts/demo.py limits                                   # forget rate-limit counters only (keeps logs and cache)
  python scripts/demo.py reset                                    # clean slate before recording
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = os.environ.get("PRISM_URL", "http://127.0.0.1:8080")
ADMIN = {"Authorization": "Bearer " + os.environ.get("ADMIN_TOKEN", "change-me-admin-token")}
KEYS = {  # the public demo keys from data/seed_keys.json
    "search": "prism-sk-search-1a2b3c", "research": "prism-sk-research-4d5e6f",
    "free": "prism-sk-free-7g8h9i", "budget": "prism-sk-budget-demo-0j1k2l",
}
ALPHA = "http://127.0.0.1:9001"
REPO = Path(__file__).resolve().parents[1]


def prompt_from(arg: str) -> str:
    """'@req_cache_a1' / '@route_011' -> the prompt with that id in the sample files; anything else is literal text."""
    if not arg.startswith("@"):
        return arg
    for name in ("sample_requests.jsonl", "routing_eval.jsonl"):
        for line in (REPO / "data" / name).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["id"] == arg[1:]:
                return row["body"]["messages"][-1]["content"] if "body" in row else row["prompt"]
    sys.exit(f"no prompt with id {arg}")


def call(path, data=None, headers=None, timeout=60):
    req = urllib.request.Request(BASE + path, method="POST" if data is not None else "GET",
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout)


def chat(team, model, prompt, stream=False):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": stream}
    t = time.perf_counter()
    try:
        return call("/v1/chat/completions", body, {"Authorization": "Bearer " + KEYS[team]}), t
    except urllib.error.HTTPError as e:
        return e, t


def show_headers(r, ms):
    print(f"< {r.status if hasattr(r, 'status') else r.code}  ({ms:.0f} ms)")
    for h in ("x-prism-provider", "x-prism-cache", "x-prism-fallback", "x-prism-cost-usd"):
        if r.headers.get(h) is not None:
            print(f"  {h:<18}: {r.headers[h]}")


def ask(team, model, prompt, stream=False):
    print(f"> {team} key, model={model}{', stream' if stream else ''}\n  \"{prompt[:110]}{'...' if len(prompt) > 110 else ''}\"")
    r, t = chat(team, model, prompt, stream)
    ms = (time.perf_counter() - t) * 1000
    if isinstance(r, urllib.error.HTTPError):  # the gateway refused the request: show why
        err = json.loads(r.read())["error"]
        print(f"< {r.code}  ({ms:.0f} ms)\n  {err['type']}: {err['message']}")
        return
    show_headers(r, ms)
    if stream:
        print("  tokens: ", end="", flush=True)
        n, first, last = 0, None, None
        for raw in r:
            line = raw.decode().strip()
            if line.startswith("data: ") and line != "data: [DONE]":
                try:
                    delta = json.loads(line[6:])["choices"][0]["delta"].get("content")
                except (ValueError, KeyError, IndexError):
                    continue
                if delta:
                    first = first or time.perf_counter()
                    last = time.perf_counter()
                    n += 1
                    print(delta, end="", flush=True)
        gap = (last - first) / max(n - 1, 1) * 1000 if first else 0
        print(f"\n  {n} chunks, about {gap:.0f} ms apart")
    else:
        text = json.loads(r.read())["choices"][0]["message"]["content"]
        print(f"  reply: {text[:140]}{'...' if len(text) > 140 else ''}")


def burst(team, n):
    print(f"{n} quick requests with the {team} key:")
    codes = []
    for i in range(n):
        r, _ = chat(team, "fast", f"burst {uuid.uuid4().hex[:6]} question {i}")
        code = getattr(r, "status", None) or r.code
        codes.append(code)
        extra = "" if code == 200 else "  " + json.loads(r.read())["error"]["type"]
        print(f"  {i + 1:>2}: {code}{extra}")
    print(f"accepted {codes.count(200)}, rejected {codes.count(429)}")


def logs(n):
    rows = json.loads(call(f"/admin/logs?limit={n}", headers=ADMIN).read())
    print(f"{'time':<9}{'key':<12}{'asked':<7}{'served by':<20}{'status':<19}{'cache':<6}{'fb':<4}reason")
    for r in rows:
        hh = r["time"][11:19]
        print(f"{hh:<9}{(r['team'] or '-'):<12}{(r['requested_model'] or '-'):<7}{r['resolved']:<20}{r['status']:<19}"
              f"{r['cache']:<6}{'yes' if r['fallback'] else '':<4}{r['route_reason'] or ''}")


def mock(port, **cfg):
    urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/admin/config",
                           data=json.dumps(cfg).encode(), method="POST"), timeout=5).read()


def alpha(mode):
    cfg = {"down": dict(mode="down"), "ok": dict(mode="ok", fail_rate=0, latency_ms=0),
           "flaky": dict(mode="ok", fail_rate=0.3, latency_ms=0), "slow": dict(mode="ok", latency_ms=8000)}[mode]
    mock(9001, **cfg)
    print(f"mock alpha -> {cfg}")


def health():
    print("gateway:", json.loads(call("/health").read()))
    for p in json.loads(call("/admin/providers/health", headers=ADMIN).read()):
        print(f"  provider {p['provider']}: circuit {p['state']}")


def limits():
    subprocess.run(["docker", "compose", "exec", "-T", "redis", "redis-cli", "flushall"], cwd=REPO, check=True, capture_output=True)
    print("rate-limit counters cleared")


def reset():
    def sql(q):
        subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "prism", "-d", "prism", "-c", q],
                       cwd=REPO, check=True, capture_output=True)
    subprocess.run(["docker", "compose", "exec", "-T", "redis", "redis-cli", "flushall"], cwd=REPO, check=True, capture_output=True)
    sql("TRUNCATE cache_entries")
    sql("DELETE FROM spend")  # budget counters back to zero, so the budget-demo key has its one request again
    sql("TRUNCATE request_logs")  # an empty console, so every row on screen comes from the recording
    mock(9001, mode="ok", fail_rate=0, latency_ms=0)
    mock(9002, mode="ok", fail_rate=0, latency_ms=0)
    print("reset: rate limits, cache, spend, request log cleared; both mocks healthy")


def main(a):
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
    elif a[0] == "health":
        health()
    elif a[0] == "ask" and len(a) >= 4:
        ask(a[1], a[2], prompt_from(a[3]), "--stream" in a)
    elif a[0] == "burst" and len(a) == 3:
        burst(a[1], int(a[2]))
    elif a[0] == "logs":
        logs(int(a[1]) if len(a) > 1 else 8)
    elif a[0] == "alpha" and len(a) == 2:
        alpha(a[1])
    elif a[0] == "limits":
        limits()
    elif a[0] == "reset":
        reset()
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
