import asyncio
import json
import uuid
from pathlib import Path
import aio_pika
from sqlalchemy import delete

from app.core.config import get_settings
from app.db.models import Document, DocumentChunk
from app.db.session import AsyncSessionLocal
from app.services.document_parser import chunk_text, extract_text
from app.services.embedding_service import embed_texts
from app.services.queue_service import INGESTION_QUEUE, declare_queues

settings = get_settings()


async def process_job(message: aio_pika.abc.AbstractIncomingMessage) -> None:
    async with message.process(requeue=False):
        payload = json.loads(message.body.decode("utf-8"))
        doc_id = uuid.UUID(payload["document_id"])
        filename = payload["filename"]
        file_path = Path(payload["file_path"])

        print(f"[worker] Processing document={doc_id} file={filename}")

        async with AsyncSessionLocal() as db:
            doc = await db.get(Document, doc_id)
            if not doc:
                print(f"[worker] Document {doc_id} not found, skipping.")
                return

            try:
                doc.status = "processing"
                await db.commit()

                raw_bytes = file_path.read_bytes()
                text = extract_text(filename, raw_bytes)
                chunks = chunk_text(text)
                vectors = await embed_texts(chunks)

                # Idempotency: remove any partial/old chunks before inserting
                await db.execute(
                    delete(DocumentChunk).where(DocumentChunk.document_id == doc_id)
                )

                chunk_rows = [
                    DocumentChunk(
                        document_id=doc_id,
                        chunk_index=idx,
                        content=content,
                        embedding=vector,
                    )
                    for idx, (content, vector) in enumerate(zip(chunks, vectors))
                ]
                db.add_all(chunk_rows)
                doc.chunk_count = len(chunk_rows)
                doc.status = "parsed"
                await db.commit()
                print(f"[worker] Done: {doc_id} ({len(chunk_rows)} chunks indexed)")
            except Exception as exc:
                doc.status = "failed"
                await db.commit()
                print(f"[worker] FAILED {doc_id}: {exc} -> sending to DLQ")
                raise
            finally:
                if file_path.exists():
                    file_path.unlink(missing_ok=True)


async def run_worker() -> None:
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=1)  # One heavy PDF per worker at a time
        queue = await declare_queues(channel)
        print(f"[worker] Listening on queue '{INGESTION_QUEUE}'...")
        await queue.consume(process_job)
        await asyncio.Future()  # Run forever


if __name__ == "__main__":
    asyncio.run(run_worker())