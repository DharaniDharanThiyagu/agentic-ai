import asyncio
from functools import lru_cache
from sentence_transformers import SentenceTransformer

from app.core.config import get_settings

settings = get_settings()


@lru_cache
def _load_model() -> SentenceTransformer:
    """Load the Hugging Face model into memory once as a singleton."""
    return SentenceTransformer(settings.embedding_model_name)


def _encode_sync(texts: list[str]) -> list[list[float]]:
    model = _load_model()
    vectors = model.encode(
        texts,
        normalize_embeddings=True,  # Makes cosine distance fast and consistent
        show_progress_bar=False,
    )
    return vectors.tolist()


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Run CPU-bound embedding off the FastAPI async event loop."""
    if not texts:
        return []
    return await asyncio.to_thread(_encode_sync, texts)


async def embed_query(query: str) -> list[float]:
    """Embed a single user search query."""
    vectors = await embed_texts([query])
    return vectors[0]