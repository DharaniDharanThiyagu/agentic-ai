import asyncio
import hashlib
import math
import os
import re
import httpx

from app.core.config import get_settings

settings = get_settings()


def _hash_embedding(text: str, dimensions: int = 384) -> list[float]:
    """Create a normalized deterministic lexical embedding without model runtimes."""
    vector = [0.0] * dimensions
    tokens = re.findall(r"[A-Za-Z0-9]+", text.lower())
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign

    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        return [value / norm for value in vector]
    return vector


def _encode_sync(texts: list[str]) -> list[list[float]]:
    return [_hash_embedding(text) for text in texts]


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Run CPU-bound embedding off the FastAPI async event loop."""
    if not texts:
        return []
    embedding_service_url = os.getenv("EMBEDDING_SERVICE_URL")
    if embedding_service_url:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                embedding_service_url,
                json={"texts": texts},
            )
            response.raise_for_status()
            return response.json()["embeddings"]
    return await asyncio.to_thread(_encode_sync, texts)


async def embed_query(query: str) -> list[float]:
    """Embed a single user search query."""
    vectors = await embed_texts([query])
    if not vectors:
        raise RuntimeError("Embedding service returned no vectors")
    return vectors[0]