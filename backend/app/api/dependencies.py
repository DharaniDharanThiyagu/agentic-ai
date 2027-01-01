from dataclasses import dataclass
import uuid

import jwt
from fastapi import Depends, Header, HTTPException, status
import secrets
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.models import Role, User, UserRole
from app.db.session import get_db
from app.core.config import get_settings

settings = get_settings()


@dataclass
class Principal:
    user: User
    roles: list[str]

    @property
    def is_admin(self) -> bool:
        return "admin" in self.roles


async def resolve_principal(access_token: str, db: AsyncSession) -> Principal:
    """Resolve identity and authorization data exclusively from trusted DB records."""
    try:
        payload = decode_access_token(access_token)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        ) from exc

    user = await db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive",
        )

    result = await db.execute(
        select(Role.slug)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id)
    )
    return Principal(user=user, roles=list(result.scalars().all()))


async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    return await resolve_principal(authorization.split(" ", 1)[1].strip(), db)


def require_roles(*allowed_roles: str):
    async def guard(principal: Principal = Depends(get_current_user)) -> Principal:
        if not principal.is_admin and not set(principal.roles).intersection(allowed_roles):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return principal
    return guard


def require_department(user_department_id: uuid.UUID | None, principal: Principal) -> None:
    if principal.is_admin:
        return
    if not principal.user.department_id or principal.user.department_id != user_department_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Department access denied")


async def require_login_or_admin_token(
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> Principal | None:
    """Allow an authenticated user or a configured administrative API token."""
    if x_admin_token:
        if settings.admin_api_token and secrets.compare_digest(
            x_admin_token, settings.admin_api_token
        ):
            return None
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid admin token")

    return await get_current_user(authorization=authorization, db=db)
