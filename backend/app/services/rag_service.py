from langsmith import traceable
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
import uuid
import json
from app.db.models import Document, DocumentChunk
from app.schemas.chat import Citation
from app.services.embedding_service import embed_query
from app.services.model_usage_service import record_model_usage
from app.services.cache_service import get_redis, make_cache_key, set_cached_json

settings = get_settings()


def apply_document_scope(
    stmt,
    department_id: object | None,
    is_admin: bool,
):
    """Apply one shared department/deletion scope to document queries."""
    stmt = stmt.where(Document.is_deleted.is_(False))
    if is_admin:
        return stmt
    if department_id is None:
        return stmt.where(Document.id.is_(None))
    return stmt.where(Document.department_id == department_id)


def normalize_retrieval_query(question: str) -> str:
    return " ".join(question.strip().split())


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


async def semantic_cache_lookup(
    db: AsyncSession,
    question: str,
    department_id: object | None,
    is_admin: bool,
) -> dict | None:
    scope = "admin" if is_admin else str(department_id or "no-department")
    scope_key = make_cache_key("rag_semantic", scope)
    query_embedding = await embed_query(question)
    try:
        redis_client = get_redis()
        async for key in redis_client.scan_iter(match=f"{scope_key}:*"):
            try:
                raw = await redis_client.get(key)
                entry = json.loads(raw) if raw else None
                if not isinstance(entry, dict):
                    continue
                citations = entry.get("citations", [])
                if citations:
                    document_ids = {
                        uuid.UUID(str(item["document_id"]))
                        for item in citations
                        if isinstance(item, dict) and item.get("document_id")
                    }
                    if document_ids:
                        valid = await db.execute(
                            select(Document)
                            .where(Document.id.in_(document_ids))
                            .where(Document.is_deleted.is_(False))
                        )
                        valid_ids = {document.id for document in valid.scalars().all()}
                        if not valid_ids:
                            continue
                        if not is_admin:
                            if department_id is None:
                                continue
                            valid_ids = {
                                document.id
                                for document in (
                                    await db.execute(
                                        select(Document)
                                        .where(Document.id.in_(document_ids))
                                        .where(Document.department_id == department_id)
                                        .where(Document.is_deleted.is_(False))
                                    )
                                ).scalars().all()
                            }
                        if valid_ids != document_ids:
                            continue
                        citations = [
                            item
                            for item in citations
                            if uuid.UUID(str(item["document_id"])) in valid_ids
                        ]
                        entry["citations"] = citations
                if cosine_similarity(
                    query_embedding,
                    entry.get("embedding", []),
                ) >= settings.rag_semantic_cache_threshold:
                    return entry
            except Exception:
                continue
    except Exception:
        return None
    return None


async def semantic_cache_store(
    question: str,
    department_id: object | None,
    is_admin: bool,
    reply: str,
    citations: list[Citation],
) -> None:
    scope = "admin" if is_admin else str(department_id or "no-department")
    scope_key = make_cache_key("rag_semantic", scope)
    entry_key = f"{scope_key}:{make_cache_key('query', normalize_retrieval_query(question)).split(':', 1)[1]}"
    await set_cached_json(
        entry_key,
        {
            "embedding": await embed_query(question),
            "reply": reply,
            "citations": [citation.model_dump(mode="json") for citation in citations],
        },
        ttl=settings.rag_semantic_cache_ttl_seconds,
    )


async def generate_retrieval_queries(
    db: AsyncSession,
    question: str,
    user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> list[str]:
    """Create a safe original-plus-rewritten retrieval query list."""
    original = normalize_retrieval_query(question)
    if not settings.llm_api_key:
        return [original]

    try:
        response = await _get_llm().ainvoke(
            [
                (
                    "system",
                    "Rewrite the user question into one concise document search query. "
                    "Preserve names, numbers and key constraints. Return only the rewritten query.",
                ),
                ("human", original),
            ]
        )
        await record_model_usage(
            db,
            response=response,
            model=settings.llm_model,
            operation="query_rewrite",
            user_id=user_id,
            correlation_id=correlation_id,
            request_id=str(uuid.uuid4()),
        )
        rewritten = normalize_retrieval_query(str(response.content))
        if rewritten and rewritten.lower() != original.lower():
            return [original, rewritten]
    except Exception:
        return [original]
    return [original]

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
    department_id: object | None = None,
    is_admin: bool = False,
    user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> list[Citation]:
    k = top_k or settings.rag_top_k
    if settings.rag_retrieval_strategy.lower() == "hybrid":
        questions = await generate_retrieval_queries(
            db,
            question,
            user_id=user_id,
            correlation_id=correlation_id,
        )
        merged: dict[tuple[uuid.UUID, str], Citation] = {}
        for retrieval_query in questions:
            citations = await hybrid_retrieve(
                db,
                retrieval_query,
                top_k=settings.rag_candidate_limit,
                rrf_k=settings.rag_rrf_k,
                department_id=department_id,
                is_admin=is_admin,
            )
            for rank, citation in enumerate(citations, start=1):
                key = (citation.document_id, citation.excerpt)
                if key not in merged or citation.similarity > merged[key].similarity:
                    merged[key] = citation

        ranked = sorted(
            merged.values(),
            key=lambda citation: citation.similarity,
            reverse=True,
        )[:k]
        return [
            Citation(
                index=index,
                document_id=citation.document_id,
                filename=citation.filename,
                chunk_index=citation.chunk_index,
                similarity=citation.similarity,
                excerpt=citation.excerpt,
            )
            for index, citation in enumerate(ranked, start=1)
        ]
    query_vector = await embed_query(question)
    distance = DocumentChunk.embedding.cosine_distance(query_vector).label("distance")

    stmt = apply_document_scope(
        select(DocumentChunk, Document.filename, distance)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(k),
        department_id,
        is_admin,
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
    department_id: object | None = None,
    is_admin: bool = False,
    user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    operation: str = "rag_answer",
) -> tuple[str, list[Citation]]:
    cached = await semantic_cache_lookup(db, question, department_id, is_admin)
    if isinstance(cached, dict) and isinstance(cached.get("reply"), str):
        citations = [
            Citation.model_validate(item)
            for item in cached.get("citations", [])
            if isinstance(item, dict)
        ]
        return cached["reply"], citations

    citations = await retrieve_relevant_chunks(
        db,
        question,
        department_id=department_id,
        is_admin=is_admin,
        user_id=user_id,
        correlation_id=correlation_id,
    )

    if not citations:
        reply = "I could not find relevant information in the uploaded documents to answer your question."
        await semantic_cache_store(
            question,
            department_id,
            is_admin,
            reply,
            [],
        )
        return reply, []

    context_text = _format_context(citations)
    messages = PROMPT_TEMPLATE.format_messages(
        context=context_text,
        question=question,
    )
    response = await _get_llm().ainvoke(
        messages,
        config={"tags": ["rag", "day7"], "metadata": {"model": settings.llm_model}},
    )
    reply = str(response.content)
    await record_model_usage(
        db,
        response=response,
        model=settings.llm_model,
        operation=operation,
        user_id=user_id,
        correlation_id=correlation_id,
        request_id=str(uuid.uuid4()),
    )
    await semantic_cache_store(
        question,
        department_id,
        is_admin,
        reply,
        citations,
    )
    return reply, citations


async def hybrid_retrieve(
    db: AsyncSession,
    question: str,
    top_k: int = 5,
    rrf_k: int = 60,
    department_id: object | None = None,
    is_admin: bool = False,
) -> list[Citation]:
    """Combine pgvector semantic search and Postgres full-text search via RRF."""
    query_vector = await embed_query(question)
    vector_literal = "[" + ",".join(str(value) for value in query_vector) + "]"

    vec_sql = text(
        """
        SELECT dc.id, dc.document_id, d.filename, dc.chunk_index, dc.content,
               (1 - (dc.embedding <=> CAST(:qvec AS vector))) AS similarity
        FROM document_chunks dc
        JOIN documents d ON dc.document_id = d.id
        WHERE dc.embedding IS NOT NULL
          AND d.is_deleted = false
          AND (:is_admin OR (:department_id IS NOT NULL AND d.department_id = :department_id))
        ORDER BY dc.embedding <=> CAST(:qvec AS vector)
        LIMIT 20
        """
    )
    vec_rows = (
        await db.execute(
            vec_sql,
            {
                "qvec": vector_literal,
                "department_id": department_id,
                "is_admin": is_admin,
            },
        )
    ).fetchall()

    fts_sql = text(
        """
        SELECT dc.id, dc.document_id, d.filename, dc.chunk_index, dc.content,
               ts_rank(
                   to_tsvector('english', dc.content),
                   plainto_tsquery('english', :q)
               ) AS rank
        FROM document_chunks dc
        JOIN documents d ON dc.document_id = d.id
        WHERE dc.search_vector
              @@ plainto_tsquery('english', :q)
          AND d.is_deleted = false
          AND (:is_admin OR (:department_id IS NOT NULL AND d.department_id = :department_id))
        ORDER BY rank DESC
        LIMIT 20
        """
    )
    fts_rows = (
        await db.execute(
            fts_sql,
            {
                "q": question,
                "department_id": department_id,
                "is_admin": is_admin,
            },
        )
    ).fetchall()

    scores: dict = {}
    records: dict = {}

    for rank_idx, row in enumerate(vec_rows, start=1):
        scores[row.id] = scores.get(row.id, 0.0) + 1.0 / (rrf_k + rank_idx)
        records[row.id] = (row, float(row.similarity))

    for rank_idx, row in enumerate(fts_rows, start=1):
        scores[row.id] = scores.get(row.id, 0.0) + 1.0 / (rrf_k + rank_idx)
        if row.id not in records:
            records[row.id] = (row, 0.0)

    ranked_ids = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)[:top_k]

    citations: list[Citation] = []
    for idx, chunk_id in enumerate(ranked_ids, start=1):
        row, similarity = records[chunk_id]
        citations.append(
            Citation(
                index=idx,
                document_id=row.document_id,
                filename=row.filename,
                chunk_index=row.chunk_index,
                similarity=round(similarity, 4),
                excerpt=row.content,
            )
        )

    return citations