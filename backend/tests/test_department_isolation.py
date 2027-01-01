import asyncio
import uuid

import pytest
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token
from app.db.models import Document
from app.services.rag_service import apply_document_scope
from app.agents.tools import read_only_sql_tool
from app.services.rag_service import cosine_similarity, normalize_retrieval_query
from tests.conftest import seed_authorization_data


def token_for(user_id: uuid.UUID, roles: list[str], department_id: uuid.UUID | None) -> str:
    return create_access_token(user_id, roles, department_id)


@pytest.mark.parametrize(
    ("employee_role", "other_department_role"),
    [
        ("employee_a", "dept_b"),
        ("employee_b", "dept_a"),
    ],
)
def test_employee_cannot_retrieve_other_department_documents(
    authorization_client,
    employee_role,
    other_department_role,
):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))

    async def query_documents():
        async with sessionmaker() as db:
            stmt = apply_document_scope(
                select(Document),
                ids[{"employee_a": "dept_a", "employee_b": "dept_b"}[employee_role]],
                False,
            )
            rows = (await db.execute(stmt)).scalars().all()
            return [row.filename for row in rows]

    filenames = asyncio.run(query_documents())
    own_department = {"employee_a": "dept_a", "employee_b": "dept_b"}[employee_role]
    assert own_department in {"dept_a", "dept_b"}
    assert ("b.txt" not in filenames) if employee_role == "employee_a" else ("a.txt" not in filenames)


def test_department_manager_scope_and_admin_scope(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))

    async def query(department_id, is_admin):
        async with sessionmaker() as db:
            stmt = apply_document_scope(select(Document), department_id, is_admin)
            return [row.filename for row in (await db.execute(stmt)).scalars().all()]

    manager_files = asyncio.run(query(ids["dept_a"], False))
    admin_files = asyncio.run(query(None, True))
    assert "b.txt" not in manager_files
    assert "a.txt" in manager_files
    assert {"a.txt", "b.txt", "no-department.txt"} <= set(admin_files)


def test_deleted_and_no_department_documents_follow_policy(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))

    async def query(department_id, is_admin):
        async with sessionmaker() as db:
            stmt = apply_document_scope(select(Document), department_id, is_admin)
            return [row.filename for row in (await db.execute(stmt)).scalars().all()]

    employee_files = asyncio.run(query(ids["dept_a"], False))
    no_department_files = asyncio.run(query(None, False))
    admin_files = asyncio.run(query(None, True))
    assert "deleted.txt" not in employee_files
    assert no_department_files == []
    assert "no-department.txt" in admin_files


def test_http_chat_denies_cross_department_conversation(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))
    token = token_for(ids["employee_a"], ["employee"], ids["dept_a"])
    response = client.post(
        "/api/v1/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "message": "What is in Department B?",
            "conversation_id": str(ids["conversation_b"]),
        },
    )
    assert response.status_code == 403, response.text


def test_http_chat_denies_user_without_department(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))
    token = token_for(ids["no_department"], ["employee"], None)
    response = client.post(
        "/api/v1/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Any documents?"},
    )
    assert response.status_code == 400


def test_websocket_chat_rejects_missing_and_invalid_auth(authorization_client):
    client, sessionmaker = authorization_client

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/api/v1/ws/chat"):
            pass
    assert exc_info.value.code == 1008

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(
            "/api/v1/ws/chat?access_token=invalid.token"
        ):
            pass
    assert exc_info.value.code == 1008


def test_websocket_chat_denies_cross_department_conversation(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))
    token = token_for(ids["employee_a"], ["employee"], ids["dept_a"])

    with client.websocket_connect(
        f"/api/v1/ws/chat?access_token={token}"
    ) as websocket:
        websocket.send_json({
            "message": "What is in Department B?",
            "conversation_id": str(ids["conversation_b"]),
        })
        message = websocket.receive_json()

    assert message["type"] == "error"
    assert "Department" in message["detail"] or "department" in message["detail"]


def test_fixed_document_query_is_department_scoped(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))

    async def execute():
        async with sessionmaker() as db:
            return await read_only_sql_tool.ainvoke(
                {"query_type": "recent_documents"},
                config={
                    "configurable": {
                        "db": db,
                        "department_id": ids["dept_a"],
                        "is_admin": False,
                    }
                },
            )

    result = asyncio.run(execute())
    assert "a.txt" in result, result
    assert "b.txt" not in result


def test_authorized_pdf_preview_serves_database_content(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))
    token = token_for(ids["employee_a"], ["employee"], ids["dept_a"])
    response = client.get(
        f"/api/v1/documents/{ids['document_a_pdf']}/preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF-")


def test_missing_document_content_returns_clear_gone_response(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))
    token = token_for(ids["employee_a"], ["employee"], ids["dept_a"])
    response = client.get(
        f"/api/v1/documents/{ids['document_missing_pdf']}/preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 410
    assert "re-upload" in response.json()["detail"]


def test_employee_cannot_preview_other_department_pdf(authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))
    token = token_for(ids["employee_a"], ["employee"], ids["dept_a"])
    response = client.get(
        f"/api/v1/documents/{ids['document_b_pdf']}/preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


def test_retrieval_query_normalization_is_deterministic():
    assert normalize_retrieval_query("  What   are   leave rules?  ") == "What are leave rules?"


def test_cosine_similarity_is_bounded_and_deterministic():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == -1.0
    assert cosine_similarity([], [1.0, 0.0]) == 0.0
