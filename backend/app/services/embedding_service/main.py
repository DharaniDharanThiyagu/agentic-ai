from functools import lru_cache
from fastapi import FastAPI
from pydantic import BaseModel, Field
from sentence_transformers import SentenceTransformer

MODEL_NAME = "BAAI/bge-small-en-v1.5"

app = FastAPI(title="Embedding Microservice", version="1.0.0")


@lru_cache
def get_model() -> SentenceTransformer:
    return SentenceTransformer(MODEL_NAME)


class EmbedRequest(BaseModel):
    texts: list[str] = Field(..., min_length=1, max_length=128)


class EmbedResponse(BaseModel):
    model: str
    dimension: int
    embeddings: list[list[float]]


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "embedding-service", "model": MODEL_NAME}


@app.post("/embed", response_model=EmbedResponse)
async def embed(payload: EmbedRequest) -> EmbedResponse:
    vectors = get_model().encode(
        payload.texts,
        normalize_embeddings=True,
        show_progress_bar=False,
    ).tolist()
    return EmbedResponse(
        model=MODEL_NAME,
        dimension=len(vectors[0]),
        embeddings=vectors,
    )