import asyncio
import os

import httpx

EMBEDDING_SERVICE_URL = os.getenv(
    "EMBEDDING_SERVICE_URL",
    "http://127.0.0.1:8001/embed",
)


async def call_embedding_service(
    texts: list[str],
    request_id: str | None = None,
    max_retries: int = 2,
) -> list[list[float]]:
    """Call the standalone embedding microservice with timeout and backoff retry."""
    headers = {"X-Request-ID": request_id} if request_id else {}
    last_error: Exception | None = None

    async with httpx.AsyncClient(timeout=15.0) as client:
        for attempt in range(max_retries + 1):
            try:
                resp = await client.post(
                    EMBEDDING_SERVICE_URL,
                    json={"texts": texts},
                    headers=headers,
                )
                resp.raise_for_status()
                return resp.json()["embeddings"]
            except Exception as exc:
                last_error = exc
                if attempt < max_retries:
                    await asyncio.sleep(0.5 * (2 ** attempt))  # 0.5s, 1.0s

    raise RuntimeError(f"Embedding service failed after {max_retries + 1} attempts: {last_error}")