from datetime import datetime, timezone
import hashlib

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Principal, get_current_user
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    verify_password,
)
from app.db.models import RefreshToken, Role, User, UserRole
from app.db.session import get_db


router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=12, max_length=128)


async def load_roles(db: AsyncSession, user_id):
    result = await db.execute(
        select(Role.slug).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
    )
    return list(result.scalars().all())


@router.post("/login")
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).strip().lower()
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    roles = await load_roles(db, user.id)
    access_token = create_access_token(user.id, roles, user.department_id)
    raw_refresh, token_hash, expires_at = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at))
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()

    settings = get_settings()
    response.set_cookie(
        "refresh_token",
        raw_refresh,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        max_age=settings.refresh_token_days * 24 * 60 * 60,
        path="/api/v1/auth",
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "user": {
            "id": str(user.id),
            "full_name": user.full_name,
            "email": user.email,
            "employee_id": user.employee_id,
            "department_id": str(user.department_id) if user.department_id else None,
            "roles": roles,
            "must_change_password": user.must_change_password,
        },
    }


@router.post("/refresh")
async def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
):
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session not found")

    token_hash = hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session is invalid")

    user = await db.get(User, record.user_id)
    if not user or not user.is_active:
        record.revoked_at = datetime.now(timezone.utc)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session is invalid")

    record.revoked_at = datetime.now(timezone.utc)
    roles = await load_roles(db, user.id)
    access_token = create_access_token(user.id, roles, user.department_id)
    raw_refresh, new_hash, expires_at = create_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=new_hash, expires_at=expires_at))
    await db.commit()

    settings = get_settings()
    response.set_cookie(
        "refresh_token",
        raw_refresh,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        max_age=settings.refresh_token_days * 24 * 60 * 60,
        path="/api/v1/auth",
    )
    return {"access_token": access_token, "token_type": "bearer", "expires_in": settings.access_token_minutes * 60}


@router.post("/logout")
async def logout(
    response: Response,
    refresh_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
):
    if refresh_token:
        token_hash = hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()
        result = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        record = result.scalar_one_or_none()
        if record:
            record.revoked_at = datetime.now(timezone.utc)
            await db.commit()
    response.delete_cookie("refresh_token", path="/api/v1/auth")
    return {"status": "logged_out"}


@router.post("/change-password")
async def change_password(
    payload: PasswordChangeRequest,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.current_password, principal.user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    from app.core.security import hash_password
    principal.user.password_hash = hash_password(payload.new_password)
    principal.user.must_change_password = False
    principal.user.updated_at = datetime.now(timezone.utc)
    refresh_result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == principal.user.id,
            RefreshToken.revoked_at.is_(None),
        )
    )
    for refresh in refresh_result.scalars().all():
        refresh.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    return {"status": "password_changed"}


@router.get("/me")
async def me(principal: Principal = Depends(get_current_user)):
    user = principal.user
    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "email": user.email,
        "employee_id": user.employee_id,
        "department_id": str(user.department_id) if user.department_id else None,
        "roles": principal.roles,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
    }
