import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import AUTH_ERRORS, NOT_FOUND, DbSession, commit_or_conflict, not_found, require_roles
from app.models import Company, CompanyType, UserRole
from app.schemas.common import Page
from app.schemas.company import CompanyCreate, CompanyRead, CompanyUpdate

router = APIRouter(prefix="/companies", tags=["Companies"], responses=AUTH_ERRORS)
directory_users = Depends(require_roles(UserRole.ADMIN, UserRole.SME_OWNER, UserRole.AGENT))
admin_only = Depends(require_roles(UserRole.ADMIN))


@router.get(
    "",
    response_model=Page[CompanyRead],
    summary="Company directory",
    description="Registered importers, exporters, forwarders and clearing agents, e.g. to pick the importer and "
    "clearing agent when creating a shipment. Available to admins, SME owners and agents (not drivers).",
    dependencies=[directory_users],
)
async def list_companies(
    db: DbSession,
    company_type: CompanyType | None = None,
    q: str | None = Query(None, description="Case-insensitive name search"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[CompanyRead]:
    stmt = select(Company)
    if company_type:
        stmt = stmt.where(Company.company_type == company_type)
    if q:
        stmt = stmt.where(Company.name.ilike(f"%{q}%"))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.scalars(stmt.order_by(Company.name).limit(limit).offset(offset))).all()
    return Page(items=[CompanyRead.model_validate(r) for r in rows], total=total or 0, limit=limit, offset=offset)


@router.post(
    "",
    response_model=CompanyRead,
    status_code=201,
    summary="Register a company",
    dependencies=[admin_only],
    responses={409: {"description": "PAN/VAT number already registered"}},
)
async def create_company(body: CompanyCreate, db: DbSession) -> Company:
    company = Company(**body.model_dump())
    db.add(company)
    await commit_or_conflict(db, "A company with this PAN/VAT number already exists")
    return company


@router.get(
    "/{company_id}", response_model=CompanyRead, summary="Get a company", dependencies=[directory_users], responses=NOT_FOUND
)
async def get_company(company_id: uuid.UUID, db: DbSession) -> Company:
    company = await db.get(Company, company_id)
    if company is None:
        raise not_found("Company")
    return company


@router.patch(
    "/{company_id}", response_model=CompanyRead, summary="Update a company", dependencies=[admin_only], responses=NOT_FOUND
)
async def update_company(company_id: uuid.UUID, body: CompanyUpdate, db: DbSession) -> Company:
    company = await db.get(Company, company_id)
    if company is None:
        raise not_found("Company")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(company, k, v)
    await db.commit()
    return company
