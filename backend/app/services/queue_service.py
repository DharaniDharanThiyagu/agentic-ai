import json
import aio_pika
from app.core.config import get_settings

settings = get_settings()

INGESTION_QUEUE = "document_ingestion"
INGESTION_DLQ = "document_ingestion_dlq"


async def declare_queues(channel: aio_pika.abc.AbstractChannel) -> aio_pika.abc.AbstractQueue:
    """Declare durable main queue wired to a Dead-Letter Queue."""
    await channel.declare_queue(INGESTION_DLQ, durable=True)
    return await channel.declare_queue(
        INGESTION_QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": INGESTION_DLQ,
        },
    )


async def publish_document_job(document_id: str, filename: str, file_path: str) -> None:
    """Publish a persistent ingestion job to RabbitMQ."""
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        await declare_queues(channel)

        payload = json.dumps({
            "document_id": document_id,
            "filename": filename,
            "file_path": file_path,
        }).encode("utf-8")

        message = aio_pika.Message(
            body=payload,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
        )
        await channel.default_exchange.publish(message, routing_key=INGESTION_QUEUE)