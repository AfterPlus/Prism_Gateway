"""Grade the auto-router on data/routing_eval.jsonl (never used for training).
Run from the gateway folder:  python -m app.routing.eval"""
import json
from pathlib import Path

from .classify import FAST_BELOW, _classify

REPO = Path(__file__).resolve().parents[3]


def load(name):
    return [json.loads(l) for l in (REPO / "data" / name).read_text(encoding="utf-8").splitlines() if l.strip()]


def best_length_cutoff(rows):
    """Length-only baseline: pick the character cutoff that does best on the TRAINING prompts
    (so the baseline is fair and never peeks at the eval set)."""
    cutoffs = sorted({len(r["prompt"]) for r in rows})
    def acc(c):
        return sum(("smart" if len(r["prompt"]) > c else "fast") == r["tier"] for r in rows) / len(rows)
    return max(cutoffs, key=acc)


def main():
    train, cases = load("routing_train.jsonl"), load("routing_eval.jsonl")
    cutoff = best_length_cutoff(train)

    right = base_right = 0
    per_tier = {"fast": [0, 0], "smart": [0, 0]}
    print(f"{'id':<10}{'expected':<9}{'got':<7}{'p_hard':<8}{'length':<8}note")
    for c in cases:
        got, p = _classify(c["prompt"])
        by_len = "smart" if len(c["prompt"]) > cutoff else "fast"
        ok, base_ok = got == c["expected_tier"], by_len == c["expected_tier"]
        right += ok
        base_right += base_ok
        per_tier[c["expected_tier"]][0] += ok
        per_tier[c["expected_tier"]][1] += 1
        print(f"{c['id']:<10}{c['expected_tier']:<9}{got:<7}{p:<8.2f}{by_len:<8}{'OK ' if ok else 'MISS'} {c['note']}")

    n = len(cases)
    print(f"\nrouter accuracy        : {right}/{n} = {right / n:.0%}  (smart if p_hard >= {FAST_BELOW})")
    print(f"length-only baseline   : {base_right}/{n} = {base_right / n:.0%}  (smart if prompt > {cutoff} chars)")
    for tier, (ok, total) in per_tier.items():
        print(f"  expected {tier:<5}: {ok}/{total} correct")


if __name__ == "__main__":
    main()
