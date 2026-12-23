from pathlib import Path
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pgvector.sqlalchemy import VECTOR
from app.db.models import Document, DocumentChunk
from app.db.session import get_db
from app.schemas.document import DocumentResponse, SearchRequest, SearchResult
from app.services.document_parser import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_SIZE_BYTES,
    chunk_text,
    extract_text,
)

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> Document:
    safe_name = Path(file.filename or "unnamed").name
    ext = Path(safe_name).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds 10 MB limit.",
        )

    document = Document(
        filename=safe_name,
        content_type=file.content_type or "application/octet-stream",
        status="pending",
    )
    db.add(document)
    await db.flush()  # Generates document.id without committing yet

    try:
        text = extract_text(safe_name, raw_bytes)
        chunks = chunk_text(text)
        vectors = await embed_texts(chunks)

        chunk_rows = [
            DocumentChunk(
                document_id=document.id,
                chunk_index=idx,
                content=chunk_content,
                embedding=vector,
            )
            for idx, (chunk_content, vector) in enumerate(zip(chunks, vectors))
        ]
        db.add_all(chunk_rows)
        document.chunk_count = len(chunk_rows)
        document.status = "parsed"
        await db.commit()
        await db.refresh(document)
    except Exception as exc:
        document.status = "failed"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to parse document: {exc}",
        ) from exc

    return document


@router.get("", response_model=list[DocumentResponse])
async def list_documents(db: AsyncSession = Depends(get_db)) -> list[Document]:
    result = await db.execute(select(Document).order_by(Document.created_at.desc()))
    return list(result.scalars().all())
@router.post("/search", response_model=list[SearchResult])
async def search_documents(
    payload: SearchRequest,
    db: AsyncSession = Depends(get_db),
) -> list[SearchResult]:
    query_vector = await embed_query(payload.query)
    distance = DocumentChunk.embedding.cosine_distance(query_vector).label("distance")

    stmt = (
        select(DocumentChunk, Document.filename, distance)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.embedding.is_not(None))
        .order_by(distance)
        .limit(payload.top_k)
    )

    rows = (await db.execute(stmt)).all()
    return [
        SearchResult(
            chunk_id=chunk.id,
            document_id=chunk.document_id,
            filename=filename,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            similarity=round(1.0 - float(dist), 4),
        )
        for chunk, filename, dist in rows
    ]