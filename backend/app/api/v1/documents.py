from pathlib import Path
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.db.models import Document, DocumentChunk
from app.db.session import get_db
from app.schemas.document import DocumentResponse, SearchRequest, SearchResult
from app.services.document_parser import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_SIZE_BYTES,
    chunk_text,
    extract_text,
)
from app.services.embedding_service import embed_query, embed_texts
from app.api.dependencies import Principal, get_current_user, require_department, require_roles

router = APIRouter(prefix="/documents", tags=["Documents"])
settings = get_settings()

SEED_DOCUMENTS = [
    (
        "employee-handbook.txt",
        """Employee Handbook

Employees should review company policies at onboarding and whenever policies change.
The standard workweek is 40 hours. Remote work requires manager approval and
employees must remain available during agreed core collaboration hours.
Employees should report workplace safety concerns to their manager or People Operations.""",
    ),
    (
        "leave-and-time-off-policy.txt",
        """Leave and Time-Off Policy

Employees should submit planned leave requests at least two weeks in advance.
Medical leave should be reported as soon as reasonably possible. Managers and
People Operations will coordinate protected leave requirements, payroll, and
return-to-work arrangements. Emergency leave requests should be communicated
to the employee's manager as soon as practical.""",
    ),
    (
        "information-security-policy.txt",
        """Information Security Policy

Employees must use approved accounts and multi-factor authentication. Passwords
must not be shared, and suspected phishing or credential compromise should be
reported to Security immediately. Confidential data must only be stored in
approved systems. Devices must use disk encryption and receive security updates.""",
    ),
]


@router.post("/seed", status_code=status.HTTP_201_CREATED)
async def seed_representative_documents(
    db: AsyncSession = Depends(get_db),
    x_seed_token: str | None = Header(default=None),
    principal: Principal = Depends(require_roles("admin")),
) -> dict:
    if not settings.seed_token or x_seed_token != settings.seed_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid seed token")

    for filename, _ in SEED_DOCUMENTS:
        existing = await db.execute(select(Document).where(Document.filename == filename))
        for document in existing.scalars().all():
            await db.delete(document)
    await db.flush()

    chunk_count = 0
    for filename, text in SEED_DOCUMENTS:
        chunks = chunk_text(text)
        embeddings = await embed_texts(chunks)
        document = Document(
            filename=filename,
            content_type="text/plain",
            status="parsed",
            chunk_count=len(chunks),
        )
        db.add(document)
        await db.flush()
        db.add_all(
            DocumentChunk(
                document_id=document.id,
                chunk_index=index,
                content=chunk,
                embedding=embedding,
            )
            for index, (chunk, embedding) in enumerate(zip(chunks, embeddings))
        )
        chunk_count += len(chunks)

    await db.commit()
    return {"documents_seeded": len(SEED_DOCUMENTS), "chunks_seeded": chunk_count}


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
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
        department_id=principal.user.department_id,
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
async def list_documents(
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> list[Document]:
    stmt = select(Document).order_by(Document.created_at.desc())
    if not principal.is_admin:
        stmt = stmt.where(Document.department_id == principal.user.department_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())
@router.post("/search", response_model=list[SearchResult])
async def search_documents(
    payload: SearchRequest,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> list[SearchResult]:
    query_vector = await embed_query(payload.query)
    distance = DocumentChunk.embedding.cosine_distance(query_vector).label("distance")

    stmt = (
        select(DocumentChunk, Document.filename, distance)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.embedding.is_not(None))
    )
    if not principal.is_admin:
        stmt = stmt.where(Document.department_id == principal.user.department_id)
    stmt = stmt.order_by(distance).limit(payload.top_k)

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