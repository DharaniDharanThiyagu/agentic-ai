import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict
from pydantic import Field  # Add to existing pydantic imports
from app.schemas.document import DocumentResponse, SearchRequest, SearchResult
from app.services.embedding_service import embed_query, embed_texts
class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    content_type: str
    status: str
    chunk_count: int
    created_at: datetime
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
