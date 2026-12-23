import re
from datetime import datetime, timezone
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.rag_service import retrieve_relevant_chunks

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|EXEC|EXECUTE)\b",
    re.IGNORECASE,
)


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
    citations = await retrieve_relevant_chunks(db, query)
    if not citations:
        return "No relevant document chunks found for this query."

    formatted = []
    for c in citations:
        formatted.append(
            f"[{c.index}] {c.filename} (chunk {c.chunk_index}, sim={c.similarity}):\n{c.excerpt}"
        )
    return "\n\n".join(formatted)


@tool
async def read_only_sql_tool(sql: str, config: RunnableConfig) -> str:
    """Execute a safe, read-only PostgreSQL SELECT query for analytics.

    Available tables and key columns:
    - documents(id, filename, content_type, status, chunk_count, created_at)
    - document_chunks(id, document_id, chunk_index, content, created_at)
    - conversations(id, title, created_at)
    - messages(id, conversation_id, role, content, agent_used, created_at)
    """
    cleaned = sql.strip().rstrip(";")

    if not cleaned.upper().startswith("SELECT"):
        return "ERROR: Only SELECT queries are allowed."
    if ";" in cleaned:
        return "ERROR: Multiple SQL statements are not allowed."
    if FORBIDDEN_SQL_PATTERN.search(cleaned):
        return "ERROR: Query contains forbidden write/DDL keywords."

    # Enforce a safe row cap if the query doesn't already specify LIMIT
    if "LIMIT" not in cleaned.upper():
        cleaned = f"{cleaned} LIMIT 50"

    db: AsyncSession = config["configurable"]["db"]
    try:
        result = await db.execute(text(cleaned))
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