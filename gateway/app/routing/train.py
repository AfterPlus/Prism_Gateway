"""Train the auto-router. Run from the gateway folder:  python -m app.routing.train"""
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score

from ..embeddings import _embed
from .features import hand_features

REPO = Path(__file__).resolve().parents[3]
OUT = Path(__file__).with_name("router.joblib")

def build(prompt: str) -> list[float]:
    # the feature vector: 384 embedding numbers + the hand-made signals
    return _embed(prompt) + hand_features(prompt)

def main():
    rows = [json.loads(l) for l in (REPO / "data" / "routing_train.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    X = np.array([build(r["prompt"]) for r in rows])
    y = np.array([1 if r["tier"] == "smart" else 0 for r in rows])  # 1 = hard

    model = LogisticRegression(max_iter=1000, class_weight="balanced")
    print("cross-validated accuracy:", round(cross_val_score(model, X, y, cv=5).mean(), 3))
    model.fit(X, y)
    joblib.dump(model, OUT)
    print("saved", OUT, "trained on", len(rows), "prompts")

if __name__ == "__main__":
    main()