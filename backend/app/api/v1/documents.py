from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import quote
import uuid

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.db.models import Document, DocumentChunk
from app.db.session import get_db
from app.schemas.document import (
    BulkDocumentAction,
    DocumentRenameRequest,
    DocumentResponse,
    SearchRequest,
    SearchResult,
)
from app.services.document_parser import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_SIZE_BYTES,
    chunk_text,
    extract_text,
)
from app.services.embedding_service import embed_query, embed_texts
from app.services.rag_service import apply_document_scope
from app.api.dependencies import (
    Principal,
    get_current_user,
    require_department,
    require_login_or_admin_token,
    require_roles,
)
from app.services.file_validation import (
    ALLOWED_DOCUMENT_EXTENSIONS,
    safe_original_filename,
    validate_file,
)
from app.services.file_storage import (
    delete_stored_file,
    resolve_stored_file,
    save_upload,
)
from app.services.cache_service import (
    delete_cached_json,
    invalidate_document_cache,
    get_cached_json,
    make_cache_key,
    set_cached_json,
)
from app.db.models import AuditLog, Department, User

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

    replaced_document_ids: set[str] = set()
    for filename, _ in SEED_DOCUMENTS:
        existing = await db.execute(select(Document).where(Document.filename == filename))
        for document in existing.scalars().all():
            replaced_document_ids.add(str(document.id))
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
            department_id=principal.user.department_id,
            uploaded_by_user_id=principal.user.id,
            is_deleted=False,
            original_filename=filename,
            file_extension=".txt",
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
    await invalidate_document_cache(replaced_document_ids)
    return {"documents_seeded": len(SEED_DOCUMENTS), "chunks_seeded": chunk_count}


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    principal: Principal | None = Depends(require_login_or_admin_token),
    department_id: uuid.UUID | None = Query(default=None),
) -> Document:
    raw_bytes = await file.read()
    try:
        safe_name, detected_mime = validate_file(
            file.filename or "unnamed",
            file.content_type or "application/octet-stream",
            raw_bytes,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if principal is not None:
        target_department_id = principal.user.department_id
    else:
        target_department_id = department_id

    if target_department_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A department must be assigned before uploading files",
        )

    stored_filename, storage_path = save_upload(
        raw_bytes,
        Path(safe_name).suffix.lower(),
    )
    document = Document(
        filename=safe_name,
        original_filename=safe_name,
        stored_filename=stored_filename,
        file_extension=Path(safe_name).suffix.lower(),
        file_size=len(raw_bytes),
        storage_path=storage_path,
        content_type=detected_mime,
        status="uploaded",
        department_id=target_department_id,
        uploaded_by_user_id=principal.user.id if principal is not None else None,
        is_deleted=False,
        file_content=raw_bytes,
        updated_at=datetime.now(timezone.utc),
    )
    db.add(document)
    await db.flush()

    if Path(safe_name).suffix.lower() in {".pdf", ".docx", ".txt", ".md"}:
        try:
            text = extract_text(safe_name, raw_bytes)
            chunks = chunk_text(text)
            vectors = await embed_texts(chunks)
            db.add_all([
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk,
                    embedding=embedding,
                )
                for index, (chunk, embedding) in enumerate(zip(chunks, vectors))
            ])
            document.chunk_count = len(chunks)
            document.status = "parsed"
        except Exception:
            document.status = "uploaded"
            document.chunk_count = 0

    db.add(AuditLog(
        actor_user_id=principal.user.id if principal is not None else None,
        action="document.upload",
        entity_type="document",
        entity_id=str(document.id),
        changes={
            "filename": safe_name,
            "file_size": len(raw_bytes),
            "department_id": str(document.department_id),
            "auth": "user" if principal is not None else "admin-token",
        },
    ))
    await db.commit()
    await db.refresh(document)
    await delete_cached_json(make_cache_key(
        "documents",
        f"{document.department_id}:list",
    ))
    return document


@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
    search: str | None = None,
    department_id: uuid.UUID | None = None,
    file_type: str | None = None,
) -> list[Document]:
    scope = "all" if principal.is_admin else str(principal.user.department_id)
    cache_key = make_cache_key(
        "document_list",
        f"{scope}:{department_id or ''}:{search or ''}:{file_type or ''}",
    )
    cached = await get_cached_json(cache_key)
    if isinstance(cached, list):
        return [DocumentResponse.model_validate(item) for item in cached]

    stmt = select(Document).where(Document.is_deleted.is_(False))
    if not principal.is_admin:
        stmt = stmt.where(Document.department_id == principal.user.department_id)
    if department_id:
        if not principal.is_admin:
            require_department(department_id, principal)
        stmt = stmt.where(Document.department_id == department_id)
    if search:
        stmt = stmt.where(Document.original_filename.ilike(f"%{search.strip()}%"))
    if file_type:
        normalized = file_type.lower().lstrip(".")
        stmt = stmt.where(Document.file_extension == f".{normalized}")
    stmt = stmt.order_by(Document.created_at.desc())
    result = await db.execute(stmt)
    documents = list(result.scalars().all())
    await set_cached_json(cache_key, [
        DocumentResponse.model_validate(document).model_dump(mode="json")
        for document in documents
    ])
    return documents


@router.post("/upload/multiple", status_code=status.HTTP_201_CREATED)
async def upload_multiple_documents(
    files: list[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    principal: Principal | None = Depends(require_login_or_admin_token),
    department_id: uuid.UUID | None = Query(default=None),
) -> dict:
    uploaded: list[Document] = []
    failed: list[dict] = []
    for file in files[:20]:
        try:
            uploaded.append(await upload_document(
                file=file,
                db=db,
                principal=principal,
                department_id=department_id,
            ))
        except HTTPException as exc:
            failed.append({"filename": file.filename or "unnamed", "detail": exc.detail})
    return {
        "uploaded": [
            {
                "id": str(document.id),
                "filename": document.original_filename or document.filename,
                "file_size": document.file_size,
                "content_type": document.content_type,
                "status": document.status,
            }
            for document in uploaded
        ],
        "failed": failed,
    }


@router.get("/statistics")
async def document_statistics(
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> dict:
    scope = "all" if principal.is_admin else str(principal.user.department_id)
    cache_key = make_cache_key("document_statistics", scope)
    cached = await get_cached_json(cache_key)
    if isinstance(cached, dict):
        return cached

    base = select(Document).where(Document.is_deleted.is_(False))
    if not principal.is_admin:
        base = base.where(Document.department_id == principal.user.department_id)

    total_result = await db.execute(select(func.count()).select_from(base.subquery()))
    size_result = await db.execute(
        select(func.coalesce(func.sum(Document.file_size), 0))
        .where(Document.is_deleted.is_(False))
        .where(
            Document.department_id == principal.user.department_id
            if not principal.is_admin
            else True
        )
    )
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    today_result = await db.execute(
        select(func.count())
        .select_from(base.where(Document.created_at >= today_start).subquery())
    )
    recent_result = await db.execute(
        base.order_by(Document.created_at.desc()).limit(5)
    )
    result = {
        "total_files": total_result.scalar_one(),
        "total_storage_bytes": size_result.scalar_one(),
        "uploads_today": today_result.scalar_one(),
        "recent_uploads": [
            {
                "id": str(document.id),
                "filename": document.original_filename or document.filename,
                "uploaded_at": document.created_at.isoformat(),
            }
            for document in recent_result.scalars().all()
        ],
    }
    await set_cached_json(cache_key, result)
    return result


def authorize_document(document: Document, principal: Principal) -> None:
    require_department(document.department_id, principal)


def authorize_manage_document(document: Document, principal: Principal) -> None:
    authorize_document(document, principal)
    if not principal.is_admin and "department_manager" not in principal.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="File management permission denied")


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> Document:
    document = await db.get(Document, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    authorize_document(document, principal)
    return document


@router.get("/{document_id}/download", response_model=None)
async def download_document(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> FileResponse | Response:
    document = await db.get(Document, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    authorize_document(document, principal)
    if not document.storage_path:
        if document.file_content:
            return Response(
                content=document.file_content,
                media_type=document.content_type,
                headers={
                    "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.original_filename or document.filename)}",
                    "Content-Length": str(len(document.file_content)),
                    "Cache-Control": "private, no-store",
                },
            )
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Stored file content is unavailable; please re-upload the document",
        )
    if document.file_content and not Path(document.storage_path).is_file():
        return Response(
            content=document.file_content,
            media_type=document.content_type,
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.original_filename or document.filename)}",
                "Content-Length": str(len(document.file_content)),
                "Cache-Control": "private, no-store",
            },
        )
    try:
        path = resolve_stored_file(document.storage_path)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Stored file content is unavailable; please re-upload the document",
        ) from exc
    return FileResponse(
        path,
        media_type=document.content_type,
        filename=document.original_filename or document.filename,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.original_filename or document.filename)}"
        },
    )


@router.get("/{document_id}/preview", response_model=None)
async def preview_document(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> FileResponse | Response:
    document = await db.get(Document, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    authorize_document(document, principal)
    if document.file_extension not in {".pdf", ".png", ".jpg", ".jpeg"}:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Preview is not supported for this file type")
    if not document.storage_path:
        if document.file_content:
            return Response(
                content=document.file_content,
                media_type=document.content_type,
                headers={
                    "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.original_filename or document.filename)}",
                    "Content-Length": str(len(document.file_content)),
                    "Cache-Control": "private, no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Stored file content is unavailable; please re-upload the document",
        )
    if document.file_content and not Path(document.storage_path).is_file():
        return Response(
            content=document.file_content,
            media_type=document.content_type,
            headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.original_filename or document.filename)}",
                "Content-Length": str(len(document.file_content)),
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    try:
        path = resolve_stored_file(document.storage_path)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Stored file content is unavailable; please re-upload the document",
        ) from exc
    return FileResponse(
        path,
        media_type=document.content_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.original_filename or document.filename)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.put("/{document_id}")
async def rename_document(
    document_id: uuid.UUID,
    payload: DocumentRenameRequest,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> DocumentResponse:
    document = await db.get(Document, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    authorize_manage_document(document, principal)
    try:
        new_name = safe_original_filename(payload.filename)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if Path(new_name).suffix.lower() != document.file_extension:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File extension cannot be changed")
    document.filename = new_name
    document.original_filename = new_name
    document.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="document.rename",
        entity_type="document",
        entity_id=str(document.id),
        changes={"filename": new_name},
    ))
    await db.commit()
    await db.refresh(document)
    await delete_cached_json(make_cache_key("documents", f"{document.department_id}:list"))
    await delete_cached_json(make_cache_key("document_statistics", "all" if principal.is_admin else str(principal.user.department_id)))
    await invalidate_document_cache({str(document.id)})
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> None:
    document = await db.get(Document, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    authorize_manage_document(document, principal)
    document.is_deleted = True
    document.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="document.delete",
        entity_type="document",
        entity_id=str(document.id),
        changes={"filename": document.original_filename or document.filename},
    ))
    await db.commit()
    await delete_cached_json(make_cache_key("documents", f"{document.department_id}:list"))
    await delete_cached_json(make_cache_key("document_statistics", "all" if principal.is_admin else str(principal.user.department_id)))
    await invalidate_document_cache({str(document.id)})


@router.post("/bulk/delete")
async def bulk_delete_documents(
    payload: BulkDocumentAction,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> dict:
    deleted = 0
    failed: list[dict] = []
    deleted_document_ids: set[str] = set()
    for document_id in payload.document_ids:
        document = await db.get(Document, document_id)
        if not document or document.is_deleted:
            failed.append({"document_id": str(document_id), "detail": "File not found"})
            continue
        try:
            authorize_manage_document(document, principal)
        except HTTPException as exc:
            failed.append({"document_id": str(document_id), "detail": exc.detail})
            continue
        document.is_deleted = True
        document.updated_at = datetime.now(timezone.utc)
        db.add(AuditLog(
            actor_user_id=principal.user.id,
            action="document.bulk_delete",
            entity_type="document",
            entity_id=str(document.id),
            changes={"filename": document.original_filename or document.filename},
        ))
        deleted += 1
        deleted_document_ids.add(str(document.id))
    await db.commit()
    await delete_cached_json(make_cache_key(
        "document_statistics",
        "all" if principal.is_admin else str(principal.user.department_id),
    ))
    await invalidate_document_cache(deleted_document_ids)
    return {"deleted": deleted, "failed": failed}
@router.post("/search", response_model=list[SearchResult])
async def search_documents(
    payload: SearchRequest,
    db: AsyncSession = Depends(get_db),
    principal: Principal | None = Depends(require_login_or_admin_token),
) -> list[SearchResult]:
    query_vector = await embed_query(payload.query)
    distance = DocumentChunk.embedding.cosine_distance(query_vector).label("distance")

    stmt = (
        select(DocumentChunk, Document.filename, distance)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.embedding.is_not(None))
    )
    stmt = apply_document_scope(
        stmt,
        principal.user.department_id if principal is not None else None,
        True if principal is None else principal.is_admin,
    )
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