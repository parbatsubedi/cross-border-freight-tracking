from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import DbSession, RedisClient, telemetry_caller
from app.models import User, UserRole
from app.schemas.telemetry import TelemetryBatchIn, TelemetryBatchResult, TelemetryIn, TelemetryResult
from app.services.tracking_pipeline import (
    DeviceInactiveError,
    DeviceNotAssignedError,
    DeviceNotFoundError,
    TrackingPipeline,
)

router = APIRouter(
    prefix="/telemetry",
    tags=["Telemetry (driver app & IoT)"],
    responses={
        401: {"description": "Neither a valid Bearer token nor X-Device-Key"},
        403: {"description": "Caller role may not submit telemetry, device deactivated, or (drivers) device not "
              "assigned to the caller's active leg"},
        404: {"description": "Unknown device_identifier"},
    },
)
Caller = Annotated[User | None, Depends(telemetry_caller)]


async def _ingest(pipeline: TrackingPipeline, fix: TelemetryIn, caller: User | None) -> TelemetryResult:
    driver = caller if caller is not None and caller.role == UserRole.DRIVER else None
    try:
        return await pipeline.ingest(fix, driver=driver)
    except DeviceNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Device '{exc}' is not registered") from exc
    except DeviceInactiveError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Device '{exc}' is deactivated") from exc
    except DeviceNotAssignedError as exc:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"Device '{exc}' is not assigned to you on an active leg at that time"
        ) from exc


@router.post(
    "",
    response_model=TelemetryResult,
    status_code=201,
    summary="Submit one GPS fix",
    description=(
        "Called by the driver mobile web app (every 5-30 s, Bearer token of a DRIVER) or a clip-on IoT tracker "
        "(`X-Device-Key`). The fix runs through the full pipeline: Extended Kalman Filter denoising -> OSRM HMM "
        "map matching -> PostGIS geofencing (milestones, status changes) -> anomaly detection -> XGBoost ETA. "
        "The response tells the app what happened, including any alerts raised."
    ),
)
async def submit(fix: TelemetryIn, caller: Caller, db: DbSession, redis: RedisClient) -> TelemetryResult:
    pipeline = TrackingPipeline(db, redis)
    result = await _ingest(pipeline, fix, caller)
    await db.commit()
    await pipeline.publish(result)
    return result


@router.post(
    "/batch",
    response_model=TelemetryBatchResult,
    status_code=201,
    summary="Upload buffered fixes (offline sync)",
    description=(
        "Fixes buffered while out of coverage (e.g. in the Trishuli gorge). They are processed in `recorded_at` "
        "order, so the filters and geofence transitions replay correctly. Mark them `is_offline_sync=true`."
    ),
)
async def submit_batch(body: TelemetryBatchIn, caller: Caller, db: DbSession, redis: RedisClient) -> TelemetryBatchResult:
    pipeline = TrackingPipeline(db, redis)
    results = [await _ingest(pipeline, fix, caller) for fix in sorted(body.points, key=lambda p: p.recorded_at)]
    await db.commit()
    if results:
        await pipeline.publish(results[-1])
    return TelemetryBatchResult(processed=len(results), results=results)
