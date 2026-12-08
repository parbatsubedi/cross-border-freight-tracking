"""Shared FastAPI dependencies: DB session, Redis, authentication and role guards."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db, get_redis
from app.core.security import decode_access_token
from app.models import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/token",
    description="Log in with phone number as `username` and the account password.",
    auto_error=False,
)

DbSession = Annotated[AsyncSession, Depends(get_db)]
RedisClient = Annotated[Redis, Depends(get_redis)]

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_optional_user(db: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]) -> User | None:
    if not token:
        return None
    user_id = decode_access_token(token)
    if user_id is None:
        raise _UNAUTHORIZED
    user = await db.get(User, user_id)
    if user is None:
        raise _UNAUTHORIZED
    return user


async def get_current_user(user: Annotated[User | None, Depends(get_optional_user)]) -> User:
    if user is None:
        raise _UNAUTHORIZED
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: UserRole) -> Callable:
    async def _guard(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {', '.join(r.value for r in roles)}")
        return user

    return _guard


async def telemetry_caller(
    user: Annotated[User | None, Depends(get_optional_user)],
    x_device_key: Annotated[
        str | None,
        Header(description="Shared ingest key for IoT trackers that cannot log in. Not needed with a Bearer token."),
    ] = None,
) -> User | None:
    """Telemetry may come from a logged-in driver/admin (Bearer) or an IoT tracker (X-Device-Key)."""
    if user is not None:
        if user.role not in (UserRole.DRIVER, UserRole.ADMIN):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only drivers, admins or devices may submit telemetry")
        return user
    if x_device_key and x_device_key == settings.DEVICE_INGEST_KEY:
        return None
    raise _UNAUTHORIZED


NOT_FOUND = {404: {"description": "Not found or not visible to the caller"}}
AUTH_ERRORS = {401: {"description": "Missing or invalid token"}, 403: {"description": "Role not permitted"}}


def not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


async def commit_or_conflict(db: AsyncSession, conflict_detail: str) -> None:
    """Commit, translating unique/foreign-key violations into 409 Conflict."""
    from sqlalchemy.exc import IntegrityError

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, conflict_detail) from exc
