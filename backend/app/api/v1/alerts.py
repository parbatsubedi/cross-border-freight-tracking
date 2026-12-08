import uuid
from datetime import datetime

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import AUTH_ERRORS, CurrentUser, DbSession
from app.models import AlertEvent, AlertEventType, Shipment
from app.repositories.shipments import scope_clause
from app.schemas.alert import AlertEventRead
from app.schemas.common import Page

router = APIRouter(prefix="/alerts", tags=["Alerts"], responses=AUTH_ERRORS)


@router.get(
    "",
    response_model=Page[AlertEventRead],
    summary="Alert feed",
    description="All alerts across the caller's shipments, newest first. Poll with `since` for a notification badge.",
)
async def list_alerts(
    user: CurrentUser,
    db: DbSession,
    shipment_id: uuid.UUID | None = None,
    event_type: list[AlertEventType] | None = Query(None, description="Repeat to filter by several types"),
    since: datetime | None = Query(None, description="Only alerts that occurred at/after this time"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[AlertEventRead]:
    stmt = select(AlertEvent).join(Shipment, Shipment.shipment_id == AlertEvent.shipment_id).where(scope_clause(user))
    if shipment_id:
        stmt = stmt.where(AlertEvent.shipment_id == shipment_id)
    if event_type:
        stmt = stmt.where(AlertEvent.event_type.in_(event_type))
    if since:
        stmt = stmt.where(AlertEvent.occurred_at >= since)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.scalars(stmt.order_by(AlertEvent.occurred_at.desc()).limit(limit).offset(offset))).all()
    return Page(items=[AlertEventRead.model_validate(r) for r in rows], total=total or 0, limit=limit, offset=offset)
