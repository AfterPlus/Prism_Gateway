def hand_features(prompt: str) -> list[float]:
    p = prompt.lower()
    return [
        len(prompt) / 1000,                                          # length
        1.0 if "```" in prompt else 0.0,                             # code block
        1.0 if any(w in p for w in ("prove", "derive", "theorem")) else 0.0,   # maths words
        1.0 if any(w in p for w in ("design", "architecture", "trade-off", "optimi", "compare")) else 0.0,  # design words
    ]