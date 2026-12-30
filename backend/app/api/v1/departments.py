from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Principal, require_roles
from app.db.models import AuditLog, Department, User
from app.db.session import get_db


router = APIRouter(prefix="/departments", tags=["Departments"])


class DepartmentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    code: str = Field(..., min_length=2, max_length=50)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool = True


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    code: str | None = Field(default=None, min_length=2, max_length=50)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


@router.get("")
async def list_departments(
    principal: Principal = Depends(require_roles("department_manager")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Department).order_by(Department.name)
    if not principal.is_admin:
        stmt = stmt.where(Department.id == principal.user.department_id)
    result = await db.execute(stmt)
    departments = list(result.scalars().all())
    response = []
    for department in departments:
        count_result = await db.execute(
            select(func.count(User.id)).where(
                User.department_id == department.id,
                User.is_active.is_(True),
            )
        )
        response.append({
            "id": str(department.id),
            "name": department.name,
            "code": department.code,
            "description": department.description,
            "is_active": department.is_active,
            "active_user_count": count_result.scalar_one(),
        })
    return response


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_department(
    payload: DepartmentCreate,
    principal: Principal = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    name = " ".join(payload.name.split())
    code = payload.code.strip().upper()
    existing = await db.execute(
        select(Department).where((Department.name.ilike(name)) | (Department.code.ilike(code)))
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Department name or code already exists")
    department = Department(name=name, code=code, description=payload.description, is_active=payload.is_active)
    db.add(department)
    await db.flush()
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="department.create",
        entity_type="department",
        entity_id=str(department.id),
        changes={"name": name, "code": code},
    ))
    await db.commit()
    await db.refresh(department)
    return {"id": str(department.id), "name": department.name, "code": department.code, "description": department.description, "is_active": department.is_active}


@router.patch("/{department_id}")
async def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdate,
    principal: Principal = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    department = await db.get(Department, department_id)
    if not department:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found")
    changes = {}
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field == "code" and value:
            value = value.strip().upper()
        setattr(department, field, value)
        changes[field] = value
    department.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="department.update",
        entity_type="department",
        entity_id=str(department.id),
        changes=changes,
    ))
    await db.commit()
    await db.refresh(department)
    return {"id": str(department.id), "name": department.name, "code": department.code, "description": department.description, "is_active": department.is_active}


@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_department(
    department_id: uuid.UUID,
    principal: Principal = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    department = await db.get(Department, department_id)
    if not department:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found")
    active_count = (await db.execute(
        select(func.count(User.id)).where(User.department_id == department.id, User.is_active.is_(True))
    )).scalar_one()
    if active_count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Department has active users; reassign users before deletion",
        )
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="department.delete",
        entity_type="department",
        entity_id=str(department.id),
        changes={"name": department.name, "code": department.code},
    ))
    await db.delete(department)
    await db.commit()
