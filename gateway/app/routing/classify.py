import asyncio

import joblib
from pathlib import Path

from .train import build  # same feature recipe as training, so they can never drift apart

MODEL_PATH = Path(__file__).with_name("router.joblib")
FAST_BELOW = 0.35  # p(hard) under this -> fast; anything else -> smart (unsure goes to the better model)

_model = None


def load_router():
    global _model
    if _model is None:
        _model = joblib.load(MODEL_PATH)


def _classify(prompt: str):
    load_router()
    p_hard = float(_model.predict_proba([build(prompt)])[0][1])  # column 1 = "smart"
    return ("fast" if p_hard < FAST_BELOW else "smart"), p_hard


async def classify(prompt: str):
    # embedding inference is CPU work: run it in a thread so other requests aren't frozen
    return await asyncio.to_thread(_classify, prompt)