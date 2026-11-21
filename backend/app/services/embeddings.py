"""Text embeddings for semantic skill matching.

Gemini when a key is configured; otherwise a deterministic character-trigram
hash embedding, which behaves like fuzzy string matching and needs no network.
"""

import hashlib
import math
import re

from app.config import settings


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm else vec


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two already-normalised vectors."""
    return sum(x * y for x, y in zip(a, b))


def fake_embed(texts: list[str]) -> list[list[float]]:
    out = []
    for text in texts:
        vec = [0.0] * settings.embed_dim
        t = " " + re.sub(r"[^a-z0-9+#.]+", " ", text.lower()).strip() + " "
        for i in range(len(t) - 2):
            h = int.from_bytes(hashlib.md5(t[i : i + 3].encode()).digest()[:4], "little")
            vec[h % settings.embed_dim] += 1.0
        out.append(_normalize(vec))
    return out


def gemini_embed(texts: list[str]) -> list[list[float]]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    out: list[list[float]] = []
    for i in range(0, len(texts), 100):
        result = client.models.embed_content(
            model=settings.embed_model,
            contents=texts[i : i + 100],
            config=types.EmbedContentConfig(
                task_type="SEMANTIC_SIMILARITY",
                output_dimensionality=settings.embed_dim,
            ),
        )
        # Dimensions below 3072 are not normalised by the API.
        out.extend(_normalize(list(e.values)) for e in result.embeddings)
    return out


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    from app.services import llm

    return fake_embed(texts) if llm.is_fake() else gemini_embed(texts)
