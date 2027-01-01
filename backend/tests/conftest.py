import asyncio
import uuid
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import create_access_token
from app.db.models import Department, Role, User, UserRole, Document, Conversation, ModelUsage
from app.db.session import get_db
from app.main import app
import app.api.v1.ws_chat as ws_chat_module

sqlite3.register_adapter(uuid.UUID, lambda value: value.hex)


@pytest.fixture()
def isolated_db():
    return asyncio.run(_build_fixture())


async def _build_fixture():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(
            lambda sync_connection: (
                Department.__table__.create(sync_connection, checkfirst=True),
                Role.__table__.create(sync_connection, checkfirst=True),
                User.__table__.create(sync_connection, checkfirst=True),
                UserRole.__table__.create(sync_connection, checkfirst=True),
                Document.__table__.create(sync_connection, checkfirst=True),
                Conversation.__table__.create(sync_connection, checkfirst=True),
                ModelUsage.__table__.create(sync_connection, checkfirst=True),
            )
        )
    return engine, async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


@pytest.fixture()
def authorization_client(isolated_db):
    engine, sessionmaker = isolated_db

    async def override_get_db():
        async with sessionmaker() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    ws_chat_module.AsyncSessionLocal = sessionmaker

    client = TestClient(app)
    yield client, sessionmaker

    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())


async def seed_authorization_data(sessionmaker):
    async with sessionmaker() as db:
        dept_a = Department(id=uuid.uuid4(), name="Department A", code="A")
        dept_b = Department(id=uuid.uuid4(), name="Department B", code="B")
        admin_role = Role(id=uuid.uuid4(), name="Administrator", slug="admin")
        manager_role = Role(id=uuid.uuid4(), name="Department Manager", slug="department_manager")
        employee_role = Role(id=uuid.uuid4(), name="Employee", slug="employee")
        db.add_all([dept_a, dept_b, admin_role, manager_role, employee_role])
        await db.flush()

        employee_a = User(
            id=uuid.uuid4(),
            full_name="Employee A",
            email="a@example.test",
            employee_id="A",
            password_hash="unused",
            department_id=dept_a.id,
            is_active=True,
        )
        employee_b = User(
            id=uuid.uuid4(),
            full_name="Employee B",
            email="b@example.test",
            employee_id="B",
            password_hash="unused",
            department_id=dept_b.id,
            is_active=True,
        )
        manager_a = User(
            id=uuid.uuid4(),
            full_name="Manager A",
            email="manager-a@example.test",
            employee_id="MA",
            password_hash="unused",
            department_id=dept_a.id,
            is_active=True,
        )
        admin = User(
            id=uuid.uuid4(),
            full_name="Administrator",
            email="admin@example.test",
            employee_id="ADM",
            password_hash="unused",
            department_id=None,
            is_active=True,
        )
        no_department = User(
            id=uuid.uuid4(),
            full_name="No Department",
            email="none@example.test",
            employee_id="NONE",
            password_hash="unused",
            department_id=None,
            is_active=True,
        )
        db.add_all([employee_a, employee_b, manager_a, admin, no_department])
        await db.flush()
        db.add_all([
            UserRole(user_id=employee_a.id, role_id=employee_role.id),
            UserRole(user_id=employee_b.id, role_id=employee_role.id),
            UserRole(user_id=manager_a.id, role_id=manager_role.id),
            UserRole(user_id=admin.id, role_id=admin_role.id),
            UserRole(user_id=no_department.id, role_id=employee_role.id),
        ])
        document_a = Document(
                id=uuid.uuid4(),
                filename="a.txt",
                original_filename="a.txt",
                content_type="text/plain",
                status="parsed",
                chunk_count=1,
                department_id=dept_a.id,
                is_deleted=False,
            )
        document_a_pdf = Document(
                id=uuid.uuid4(),
                filename="sample.pdf",
                original_filename="sample.pdf",
                content_type="application/pdf",
                file_extension=".pdf",
                file_size=9,
                status="parsed",
                chunk_count=1,
                department_id=dept_a.id,
                is_deleted=False,
                file_content=b"%PDF-1.4",
            )
        document_b = Document(
                id=uuid.uuid4(),
                filename="b.txt",
                original_filename="b.txt",
                content_type="text/plain",
                status="parsed",
                chunk_count=1,
                department_id=dept_b.id,
                is_deleted=False,
            )
        document_deleted = Document(
                id=uuid.uuid4(),
                filename="deleted.txt",
                original_filename="deleted.txt",
                content_type="text/plain",
                status="parsed",
                chunk_count=1,
                department_id=dept_a.id,
                is_deleted=True,
            )
        document_b_pdf = Document(
            id=uuid.uuid4(),
            filename="department-b.pdf",
            original_filename="department-b.pdf",
            content_type="application/pdf",
            file_extension=".pdf",
            file_size=9,
            status="parsed",
            chunk_count=1,
            department_id=dept_b.id,
            is_deleted=False,
            file_content=b"%PDF-1.4",
        )
        document_no_department = Document(
                id=uuid.uuid4(),
                filename="no-department.txt",
                original_filename="no-department.txt",
                content_type="text/plain",
                status="parsed",
                chunk_count=1,
                department_id=None,
                is_deleted=False,
            )
        document_missing_pdf = Document(
            id=uuid.uuid4(),
            filename="missing.pdf",
            original_filename="missing.pdf",
            content_type="application/pdf",
            file_extension=".pdf",
            file_size=None,
            status="parsed",
            chunk_count=0,
            department_id=dept_a.id,
            is_deleted=False,
            file_content=None,
        )
        db.add_all([
            document_a,
            document_a_pdf,
            document_b,
            document_b_pdf,
            document_deleted,
            document_no_department,
            document_missing_pdf,
        ])
        conversation_b = Conversation(
            id=uuid.uuid4(),
            title="Department B chat",
            department_id=dept_b.id,
        )
        db.add(conversation_b)
        await db.commit()
        return {
            "dept_a": dept_a.id,
            "dept_b": dept_b.id,
            "employee_a": employee_a.id,
            "employee_b": employee_b.id,
            "manager_a": manager_a.id,
            "admin": admin.id,
            "no_department": no_department.id,
            "conversation_b": conversation_b.id,
            "document_a_pdf": document_a_pdf.id,
            "document_missing_pdf": document_missing_pdf.id,
            "document_b_pdf": document_b_pdf.id,
        }
