from datetime import datetime, timezone
from typing import Literal
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.rag_service import retrieve_relevant_chunks

FixedQueryType = Literal[
    "document_count",
    "document_status_count",
    "recent_documents",
    "conversation_count",
    "recent_conversations",
]

FIXED_QUERIES: dict[str, str] = {
    "document_count": "SELECT count(*) AS document_count FROM documents WHERE is_deleted = false",
    "document_status_count": (
        "SELECT status, count(*) AS document_count FROM documents "
        "WHERE is_deleted = false GROUP BY status ORDER BY document_count DESC"
    ),
    "recent_documents": (
        "SELECT id, filename, status, chunk_count, created_at FROM documents "
        "WHERE is_deleted = false ORDER BY created_at DESC LIMIT 10"
    ),
    "conversation_count": "SELECT count(*) AS conversation_count FROM conversations",
    "recent_conversations": (
        "SELECT id, title, created_at FROM conversations "
        "ORDER BY created_at DESC LIMIT 10"
    ),
}


@tool
async def get_current_utc_time() -> str:
    """Return the current date and time in UTC ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


@tool
async def search_documents_tool(query: str, config: RunnableConfig) -> str:
    """Search uploaded enterprise documents using semantic vector similarity.

    Use this tool whenever the user asks about company policies, manuals,
    uploaded PDFs, DOCX, TXT, or Markdown files.
    """
    db: AsyncSession = config["configurable"]["db"]
    department_id = config["configurable"].get("department_id")
    is_admin = bool(config["configurable"].get("is_admin"))
    citations = await retrieve_relevant_chunks(
        db,
        query,
        department_id=department_id,
        is_admin=is_admin,
    )
    if not citations:
        return "No relevant document chunks found for this query."

    formatted = []
    for c in citations:
        formatted.append(
            f"[{c.index}] {c.filename} (chunk {c.chunk_index}, sim={c.similarity}):\n{c.excerpt}"
        )
    return "\n\n".join(formatted)


@tool
async def read_only_sql_tool(query_type: FixedQueryType, config: RunnableConfig) -> str:
    """Run one approved, fixed read-only analytics query."""
    cleaned = FIXED_QUERIES.get(query_type)
    if cleaned is None:
        return "ERROR: Unsupported fixed query."
    db: AsyncSession = config["configurable"]["db"]
    department_id = config["configurable"].get("department_id")
    is_admin = bool(config["configurable"].get("is_admin"))
    scoped_query = cleaned
    params: dict = {}

    if query_type in {"document_count", "document_status_count", "recent_documents"}:
        if is_admin:
            scoped_query = cleaned
        else:
            if department_id is None:
                return "Query returned 0 rows."
            scoped_query = cleaned.replace(
                "WHERE is_deleted = false",
                "WHERE is_deleted = false AND department_id = :department_id",
            )
            params["department_id"] = getattr(department_id, "hex", str(department_id))
    elif query_type in {"conversation_count", "recent_conversations"}:
        if is_admin:
            scoped_query = cleaned
        elif query_type == "conversation_count":
            if department_id is None:
                return "Query returned 0 rows."
            scoped_query = (
                "SELECT count(*) AS conversation_count FROM conversations "
                "WHERE department_id = :department_id"
            )
            params["department_id"] = getattr(department_id, "hex", str(department_id))
        else:
            if department_id is None:
                return "Query returned 0 rows."
            scoped_query = (
                "SELECT id, title, created_at FROM conversations "
                "WHERE department_id = :department_id "
                "ORDER BY created_at DESC LIMIT 10"
            )
            params["department_id"] = getattr(department_id, "hex", str(department_id))
    try:
        result = await db.execute(text(scoped_query), params)
        rows = result.fetchall()
        columns = list(result.keys())
        if not rows:
            return "Query returned 0 rows."

        lines = [" | ".join(columns)]
        for row in rows:
            lines.append(" | ".join(str(v) for v in row))
        return "\n".join(lines)
    except Exception as exc:
        return f"SQL ERROR: {exc}"


AGENT_TOOLS = [get_current_utc_time, search_documents_tool, read_only_sql_tool]