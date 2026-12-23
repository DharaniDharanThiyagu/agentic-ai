from langsmith import traceable
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Document, DocumentChunk
from app.schemas.chat import Citation
from app.services.embedding_service import embed_query

settings = get_settings()

SYSTEM_PROMPT = """You are an Enterprise Knowledge Assistant.
Answer the user's question using ONLY the numbered context passages below.
Rules:
1. Cite your sources inline using brackets like [1] or [2].
2. If the context does not contain enough information to answer accurately, respond clearly: "I could not find this information in the uploaded documents."
3. Do not invent facts, policies, or numbers not present in the context.

Context:
{context}"""

PROMPT_TEMPLATE = ChatPromptTemplate.from_messages([
    ("system", SYSTEM_PROMPT),
    ("human", "{question}"),
])


def _get_llm() -> ChatOpenAI:
    if not settings.llm_api_key:
        raise ValueError("LLM_API_KEY is not configured in .env")
    return ChatOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        temperature=0.0,  # Deterministic, low-hallucination answers
    )

def _format_context(citations: list[Citation]) -> str:
    return "\n\n".join(
        f"[{c.index}] Source: {c.filename} (Chunk {c.chunk_index})\n{c.excerpt}"
        for c in citations
    )

@traceable(name="pgvector_retrieve", run_type="retriever")
async def retrieve_relevant_chunks(
    db: AsyncSession,
    question: str,
    top_k: int | None = None,
) -> list[Citation]:
    k = top_k or settings.rag_top_k
    query_vector = await embed_query(question)
    distance = DocumentChunk.embedding.cosine_distance(query_vector).label("distance")

    stmt = (
        select(DocumentChunk, Document.filename, distance)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(k)
    )

    rows = (await db.execute(stmt)).all()
    citations: list[Citation] = []

    for idx, (chunk, filename, dist) in enumerate(rows, start=1):
        similarity = round(1.0 - float(dist), 4)
        if similarity < settings.rag_min_similarity:
            continue
        citations.append(
            Citation(
                index=idx,
                document_id=chunk.document_id,
                filename=filename,
                chunk_index=chunk.chunk_index,
                similarity=similarity,
                excerpt=chunk.content,
            )
        )

    return citations


@traceable(name="rag_answer_pipeline", run_type="chain")
async def answer_with_rag(
    db: AsyncSession,
    question: str,
) -> tuple[str, list[Citation]]:
    citations = await retrieve_relevant_chunks(db, question)

    if not citations:
        return (
            "I could not find relevant information in the uploaded documents to answer your question.",
            [],
        )

    context_text = _format_context(citations)
    chain = PROMPT_TEMPLATE | _get_llm() | StrOutputParser()
    reply = await chain.ainvoke(
        {"context": context_text, "question": question},
        config={"tags": ["rag", "day7"], "metadata": {"model": settings.llm_model}},
    )
    return reply, citations