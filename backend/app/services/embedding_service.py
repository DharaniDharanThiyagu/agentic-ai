import asyncio
import os
import httpx

from app.core.config import get_settings

settings = get_settings()


_model = None


def _get_model():
    global _model
    if _model is None:
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise RuntimeError(
                "FastEmbed is required. Run the app in the Python 3.11 container "
                "or install fastembed."
            ) from exc
        _model = TextEmbedding(model_name=settings.embedding_model_name)
    return _model


def _encode_sync(texts: list[str]) -> list[list[float]]:
    embeddings = _get_model().embed(texts)
    return [vector.tolist() for vector in embeddings]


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
    if not os.getenv("EMBEDDING_SERVICE_URL"):
        return await asyncio.to_thread(_encode_sync, texts)
    raise RuntimeError("Embedding service configuration did not return embeddings")


async def embed_query(query: str) -> list[float]:
    """Embed a single user search query."""
    vectors = await embed_texts([query])
    if not vectors:
        raise RuntimeError("Embedding service returned no vectors")
    return vectors[0]