import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Principal, require_department, require_roles
from app.core.security import hash_password
from app.db.models import AuditLog, Department, RefreshToken, Role, User, UserRole
from app.db.session import get_db


router = APIRouter(prefix="/users", tags=["Users"])


class UserCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    email: EmailStr
    employee_id: str = Field(..., min_length=1, max_length=100)
    department_id: uuid.UUID
    role_slug: str = Field(default="employee", pattern="^(admin|department_manager|employee)$")
    temporary_password: str = Field(..., min_length=12, max_length=128)
    is_active: bool = True


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    email: EmailStr | None = None
    employee_id: str | None = Field(default=None, min_length=1, max_length=100)
    department_id: uuid.UUID | None = None
    role_slug: str | None = Field(default=None, pattern="^(admin|department_manager|employee)$")
    is_active: bool | None = None


class PasswordReset(BaseModel):
    new_password: str = Field(..., min_length=12, max_length=128)


async def load_role_slugs(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    result = await db.execute(
        select(Role.slug)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    )
    return list(result.scalars().all())


async def replace_role(db: AsyncSession, user: User, role_slug: str) -> None:
    result = await db.execute(select(UserRole).where(UserRole.user_id == user.id))
    for assignment in list(result.scalars().all()):
        await db.delete(assignment)
    role_result = await db.execute(select(Role).where(Role.slug == role_slug))
    role = role_result.scalar_one_or_none()
    if not role:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid role")
    db.add(UserRole(user_id=user.id, role_id=role.id))


def public_user(user: User, roles: list[str], department_name: str | None) -> dict:
    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "email": user.email,
        "employee_id": user.employee_id,
        "department_id": str(user.department_id) if user.department_id else None,
        "department_name": department_name,
        "roles": roles,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
    }


@router.get("")
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = None,
    department_id: uuid.UUID | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    principal: Principal = Depends(require_roles("department_manager")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).join(Department, Department.id == User.department_id, isouter=True)
    if not principal.is_admin:
        stmt = stmt.where(User.department_id == principal.user.department_id)
    if department_id:
        if not principal.is_admin:
            require_department(department_id, principal)
        stmt = stmt.where(User.department_id == department_id)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(pattern), User.email.ilike(pattern), User.employee_id.ilike(pattern)))
    if role:
        stmt = stmt.join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id).where(Role.slug == role)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await db.execute(count_stmt)).scalar_one()
    result = await db.execute(stmt.order_by(User.full_name).offset((page - 1) * page_size).limit(page_size))
    users = list(result.scalars().unique().all())

    items = []
    for user in users:
        department = await db.get(Department, user.department_id) if user.department_id else None
        items.append(public_user(user, await load_role_slugs(db, user.id), department.name if department else None))
    return {"items": items, "page": page, "page_size": page_size, "total": total}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    principal: Principal = Depends(require_roles("department_manager")),
    db: AsyncSession = Depends(get_db),
):
    if not principal.is_admin:
        require_department(payload.department_id, principal)
        if payload.role_slug != "employee":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Managers may only create employees")

    department = await db.get(Department, payload.department_id)
    if not department or not department.is_active:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Department is invalid or inactive")

    email = str(payload.email).strip().lower()
    employee_id = payload.employee_id.strip()
    result = await db.execute(
        select(User).where(or_(User.email == email, User.employee_id == employee_id))
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email or employee ID already exists")

    user = User(
        full_name=" ".join(payload.full_name.split()),
        email=email,
        employee_id=employee_id,
        department_id=department.id,
        password_hash=hash_password(payload.temporary_password),
        is_active=payload.is_active,
        must_change_password=True,
    )
    db.add(user)
    await db.flush()
    await replace_role(db, user, payload.role_slug)
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="user.create",
        entity_type="user",
        entity_id=str(user.id),
        changes={"email": email, "department_id": str(department.id), "role": payload.role_slug},
    ))
    await db.commit()
    await db.refresh(user)
    return public_user(user, await load_role_slugs(db, user.id), department.name)


@router.get("/{user_id}")
async def get_user(
    user_id: uuid.UUID,
    principal: Principal = Depends(require_roles("department_manager")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    require_department(user.department_id, principal)
    department = await db.get(Department, user.department_id) if user.department_id else None
    return public_user(user, await load_role_slugs(db, user.id), department.name if department else None)


@router.patch("/{user_id}")
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    principal: Principal = Depends(require_roles("department_manager")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    require_department(user.department_id, principal)
    changes = {}

    for field, value in payload.model_dump(exclude_unset=True).items():
        if field == "role_slug":
            continue
        if field == "email" and value:
            value = str(value).strip().lower()
        if field == "department_id" and value:
            if not principal.is_admin:
                require_department(value, principal)
                raise_for_manager_role = payload.role_slug in {"admin", "department_manager"}
                if raise_for_manager_role:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Managers cannot assign elevated roles")
        setattr(user, field, value)
        changes[field] = str(value) if isinstance(value, uuid.UUID) else value

    if payload.email:
        duplicate = await db.execute(
            select(User).where(User.email == str(payload.email).lower(), User.id != user.id)
        )
        if duplicate.scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists")
    if payload.employee_id:
        duplicate = await db.execute(
            select(User).where(User.employee_id == payload.employee_id.strip(), User.id != user.id)
        )
        if duplicate.scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Employee ID already exists")

    if payload.role_slug:
        if not principal.is_admin and payload.role_slug != "employee":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Managers cannot assign elevated roles")
        await replace_role(db, user, payload.role_slug)
        changes["role_slug"] = payload.role_slug

    user.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="user.update",
        entity_type="user",
        entity_id=str(user.id),
        changes=changes,
    ))
    await db.commit()
    await db.refresh(user)
    department = await db.get(Department, user.department_id) if user.department_id else None
    return public_user(user, await load_role_slugs(db, user.id), department.name if department else None)


@router.post("/{user_id}/reset-password")
async def reset_password(
    user_id: uuid.UUID,
    payload: PasswordReset,
    principal: Principal = Depends(require_roles("department_manager")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    require_department(user.department_id, principal)
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = True
    refresh_result = await db.execute(select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)))
    for refresh in refresh_result.scalars().all():
        refresh.revoked_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="user.reset_password",
        entity_type="user",
        entity_id=str(user.id),
        changes={"password_reset": True},
    ))
    await db.commit()
    return {"status": "password_reset"}


@router.patch("/{user_id}/status")
async def set_user_status(
    user_id: uuid.UUID,
    is_active: bool,
    principal: Principal = Depends(require_roles("department_manager")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    require_department(user.department_id, principal)
    if user.id == principal.user.id and not is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own account")
    user.is_active = is_active
    user.updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="user.status",
        entity_type="user",
        entity_id=str(user.id),
        changes={"is_active": is_active},
    ))
    await db.commit()
    return {"id": str(user.id), "is_active": user.is_active}


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: uuid.UUID,
    principal: Principal = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == principal.user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot delete your own account")
    db.add(AuditLog(
        actor_user_id=principal.user.id,
        action="user.delete",
        entity_type="user",
        entity_id=str(user.id),
        changes={"email": user.email},
    ))
    await db.delete(user)
    await db.commit()
