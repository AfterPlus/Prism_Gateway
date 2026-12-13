import asyncio

import numpy as np
from fastembed import TextEmbedding

model = None


def load_model():
    global model
    if model is None:
        model = TextEmbedding("BAAI/bge-small-en-v1.5")


def _embed(text: str) -> list[float]:
    load_model()  # no-op once loaded; protects against being called before startup loaded it
    vector = np.array(list(model.embed([text]))[0], dtype=np.float32)
    vector = vector / np.linalg.norm(vector)
    return vector.tolist()


async def embed(text: str) -> list[float]:
    # model inference is CPU-bound: run it in a thread so other requests aren't frozen
    return await asyncio.to_thread(_embed, text)
