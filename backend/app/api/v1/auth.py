from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import AUTH_ERRORS, CurrentUser, DbSession
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.schemas.auth import LoginRequest, Token
from app.schemas.common import _normalize_phone
from app.schemas.user import UserRead, UserUpdate

router = APIRouter(prefix="/auth", tags=["Auth"])


async def _authenticate(db, phone: str, password: str) -> Token:
    user = (await db.scalars(select(User).where(User.phone_number == phone))).one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect phone number or password")
    token, ttl = create_access_token(user.user_id, user.role.value)
    return Token(access_token=token, expires_in=ttl, user=UserRead.model_validate(user))


@router.post(
    "/login",
    response_model=Token,
    summary="Log in (JSON)",
    description="Frontend login. Returns a JWT to send as `Authorization: Bearer <token>`, plus the user profile "
    "(role and `preferred_lang` drive the UI: English / नेपाली / 中文).",
    responses={401: {"description": "Wrong phone number or password"}},
)
async def login(body: LoginRequest, db: DbSession) -> Token:
    return await _authenticate(db, body.phone_number, body.password)


@router.post(
    "/token",
    response_model=Token,
    summary="Log in (OAuth2 form, used by Swagger 'Authorize')",
    description="Same as `/auth/login` but accepts `application/x-www-form-urlencoded` with `username` = phone number.",
    responses={401: {"description": "Wrong phone number or password"}},
)
async def token(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> Token:
    try:
        phone = _normalize_phone(form.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect phone number or password") from exc
    return await _authenticate(db, phone, form.password)


@router.get("/me", response_model=UserRead, summary="Current user profile", responses=AUTH_ERRORS)
async def me(user: CurrentUser) -> User:
    return user


@router.patch(
    "/me",
    response_model=UserRead,
    summary="Update own profile",
    description="Change display name, UI language (`en`, `ne`, `zh`) or password.",
    responses=AUTH_ERRORS,
)
async def update_me(body: UserUpdate, user: CurrentUser, db: DbSession) -> User:
    data = body.model_dump(exclude_unset=True)
    if "password" in data:
        user.password_hash = hash_password(data.pop("password"))
    for k, v in data.items():
        setattr(user, k, v)
    await db.commit()
    return user
