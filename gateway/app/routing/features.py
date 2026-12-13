"""Hand-made signals about a prompt. The router combines these with the prompt's embedding.
The list must always have the same length and order: train.py and classify.py both rely on that."""

MATH_WORDS = ("prove", "derive", "theorem", "induction", "integral", "equation", "show that")
DESIGN_WORDS = ("design", "architecture", "trade-off", "tradeoff", "optimi", "compare", "recommend",
                "scalab", "migrat", "strategy", "roadmap", "threat model")
REASONING_WORDS = ("why", "explain", "step by step", "reasoning", "estimate", "justify", "analy",
                   "critique", "diagnos", "root cause", "likely causes")
CODE_WORDS = ("implement", "write a function", "algorithm", "refactor", "complexity", "thread-safe",
              "race condition", "regular expression")
MATH_SYMBOLS = "∫∑√^=<>"


def _has(text: str, words) -> float:
    return 1.0 if any(w in text for w in words) else 0.0


def hand_features(prompt: str) -> list[float]:
    p = prompt.lower()
    return [
        min(len(prompt) / 1000, 3.0),                    # length (capped, so one huge paste can't dominate)
        1.0 if "```" in prompt else 0.0,                 # contains a code block
        _has(p, MATH_WORDS),                             # maths / proof wording
        _has(p, DESIGN_WORDS),                           # design / trade-off wording
        _has(p, REASONING_WORDS),                        # asks for reasoning, not a lookup
        _has(p, CODE_WORDS),                             # non-trivial coding wording
        float(sum(prompt.count(c) for c in MATH_SYMBOLS)),  # maths symbols
    ]
