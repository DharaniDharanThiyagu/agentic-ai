import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    content_type: str
    status: str
    chunk_count: int
    created_at: datetime
    original_filename: str | None = None
    stored_filename: str | None = None
    file_extension: str | None = None
    file_size: int | None = None
    department_id: uuid.UUID | None = None
    uploaded_by_user_id: uuid.UUID | None = None
    updated_at: datetime | None = None
    is_deleted: bool = False
class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)


class SearchResult(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    chunk_index: int
    content: str
    similarity: float


class DocumentRenameRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)


class BulkDocumentAction(BaseModel):
    document_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=100)