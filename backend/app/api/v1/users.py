import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import AUTH_ERRORS, NOT_FOUND, CurrentUser, DbSession, commit_or_conflict, not_found, require_roles
from app.core.security import hash_password
from app.models import User, UserRole
from app.schemas.common import Page
from app.schemas.user import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"], responses=AUTH_ERRORS)
managers = Depends(require_roles(UserRole.ADMIN, UserRole.SME_OWNER))


def _can_manage(actor: User, target_company_id: uuid.UUID | None) -> bool:
    return actor.role == UserRole.ADMIN or (actor.company_id is not None and actor.company_id == target_company_id)


@router.get(
    "",
    response_model=Page[UserRead],
    summary="List users",
    description="Admins see everyone; SME owners see their company's users.",
    dependencies=[managers],
)
async def list_users(
    user: CurrentUser,
    db: DbSession,
    role: UserRole | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[UserRead]:
    stmt = select(User)
    if user.role != UserRole.ADMIN:
        stmt = stmt.where(User.company_id == user.company_id)
    if role:
        stmt = stmt.where(User.role == role)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.scalars(stmt.order_by(User.full_name).limit(limit).offset(offset))).all()
    return Page(items=[UserRead.model_validate(r) for r in rows], total=total or 0, limit=limit, offset=offset)


@router.post(
    "",
    response_model=UserRead,
    status_code=201,
    summary="Create a user",
    description="Admins may create any user. SME owners may add users to their own company (not admins).",
    dependencies=[managers],
    responses={409: {"description": "Phone number already registered"}},
)
async def create_user(body: UserCreate, user: CurrentUser, db: DbSession) -> User:
    if user.role != UserRole.ADMIN:
        if body.role == UserRole.ADMIN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can create admins")
        if body.company_id != user.company_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only add users to your own company")
    data = body.model_dump(exclude={"password"})
    new_user = User(**data, password_hash=hash_password(body.password))
    db.add(new_user)
    await commit_or_conflict(db, "A user with this phone number already exists")
    return new_user


@router.get("/{user_id}", response_model=UserRead, summary="Get a user", dependencies=[managers], responses=NOT_FOUND)
async def get_user(user_id: uuid.UUID, user: CurrentUser, db: DbSession) -> User:
    target = await db.get(User, user_id)
    if target is None or not _can_manage(user, target.company_id):
        raise not_found("User")
    return target


@router.patch("/{user_id}", response_model=UserRead, summary="Update a user", dependencies=[managers], responses=NOT_FOUND)
async def update_user(user_id: uuid.UUID, body: UserUpdate, user: CurrentUser, db: DbSession) -> User:
    target = await db.get(User, user_id)
    if target is None or not _can_manage(user, target.company_id):
        raise not_found("User")
    data = body.model_dump(exclude_unset=True)
    if "password" in data:
        target.password_hash = hash_password(data.pop("password"))
    for k, v in data.items():
        setattr(target, k, v)
    await db.commit()
    return target
