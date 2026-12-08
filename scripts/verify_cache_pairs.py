"""Cache pairs against the live gateway: paraphrases hit, near-miss misses, other team misses."""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8080"
KEYS = {"search": "prism-sk-search-1a2b3c", "free": "prism-sk-free-7g8h9i"}
rows = {}
for line in open("data/sample_requests.jsonl", encoding="utf-8"):
    r = json.loads(line)
    if r["id"].startswith("req_cache"):
        rows[r["id"]] = r["body"]


def ask(team, rid):
    req = urllib.request.Request(BASE + "/v1/chat/completions", data=json.dumps(rows[rid]).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEYS[team]})
    with urllib.request.urlopen(req, timeout=30) as resp:
        h = {k.lower(): v for k, v in resp.headers.items()}
        resp.read()
        return h["x-prism-cache"], h["x-prism-cost-usd"]


def show(team, rid, expect, note):
    got, cost = ask(team, rid)
    print(f"{team:<7}{rid:<14}expected={expect:<5} got={got:<5} cost={cost:<12} {note}  [{'OK' if got == expect else 'DIFFERENT'}]")


print("similarity (cosine, bge-small-en-v1.5)")
sys.path.insert(0, "gateway")
import numpy as np  # noqa: E402
from app.embeddings import _embed  # noqa: E402

v = {k: np.array(_embed(b["messages"][-1]["content"])) for k, b in rows.items()}
for a, b in (("req_cache_a1", "req_cache_a2"), ("req_cache_b1", "req_cache_b2"), ("req_cache_a1", "req_cache_a3")):
    print(f"  {a} vs {b}: {float(np.dot(v[a], v[b])):.3f}")

print("\nsearch key (threshold 0.92)")
show("search", "req_cache_a1", "miss", "first ask")
show("search", "req_cache_a1", "hit", "exact repeat")
show("search", "req_cache_a2", "hit", "paraphrase of a1")
show("search", "req_cache_a3", "miss", "near-miss: similar words, different intent")
show("search", "req_cache_b1", "miss", "first ask")
show("search", "req_cache_b2", "miss", "paraphrase of b1, similarity 0.869 < 0.92 (soft case)")

print("\nfree-tier key (threshold 0.85) - separate tenant, same prompts")
show("free", "req_cache_a1", "miss", "cross-tenant: search already cached this exact prompt")
show("free", "req_cache_b1", "miss", "first ask")
show("free", "req_cache_b2", "hit", "paraphrase of b1, similarity 0.869 >= 0.85")
