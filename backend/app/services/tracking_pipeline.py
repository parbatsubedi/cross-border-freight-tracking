"""Telemetry ingestion pipeline: raw GPS fix -> EKF -> HMM map matching -> persistence ->
geofencing -> anomaly detection -> XGBoost ETA -> live broadcast.

The caller owns the transaction and commits after ``ingest`` returns.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from geoalchemy2.shape import from_shape
from redis.asyncio import Redis
from shapely.geometry import Point
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AlertEvent, Device, ShipmentStatus, TelemetryLog, User
from app.repositories import shipments as shipment_repo
from app.schemas.alert import AlertEventRead
from app.schemas.telemetry import TelemetryIn, TelemetryResult
from app.services.algorithms.anomaly_detector import AnomalyDetector
from app.services.algorithms.cold_chain import ColdChainMonitor
from app.services.algorithms.eta_predictor import estimate_avg_grade, get_eta_predictor, is_monsoon_season
from app.services.algorithms.geofence_service import GeofenceService
from app.services.algorithms.kalman_filter import GPSKalmanService
from app.services.algorithms.map_matcher import MapMatcher

logger = logging.getLogger(__name__)

LIVE_CHANNEL = "shipment:{shipment_id}:live"


class DeviceNotFoundError(Exception):
    pass


class DeviceInactiveError(Exception):
    pass


class DeviceNotAssignedError(Exception):
    """A driver reported for a device that is not on a leg they are driving at that time."""


class TrackingPipeline:
    def __init__(self, session: AsyncSession, redis: Redis) -> None:
        self.session = session
        self.redis = redis
        self.ekf = GPSKalmanService(redis)
        self.matcher = MapMatcher(redis)
        self.geofences = GeofenceService(session, redis)
        self.anomalies = AnomalyDetector(session, redis)
        self.cold_chain = ColdChainMonitor(session, redis)
        self.eta = get_eta_predictor()

    async def _device(self, identifier: str) -> Device:
        device = (await self.session.scalars(select(Device).where(Device.device_identifier == identifier))).one_or_none()
        if device is None:
            raise DeviceNotFoundError(identifier)
        if not device.is_active:
            raise DeviceInactiveError(identifier)
        return device

    async def ingest(self, fix: TelemetryIn, driver: User | None = None) -> TelemetryResult:
        """Process one fix. ``driver``: when set, the device must be on a leg this driver is driving."""
        device = await self._device(fix.device_identifier)
        if driver is not None:
            assignment = await shipment_repo.active_shipment_for_device(self.session, device.device_id, fix.recorded_at)
            if assignment is None or assignment[1].driver_phone != driver.phone_number:
                raise DeviceNotAssignedError(fix.device_identifier)
        if device.last_seen_at is None or fix.recorded_at > device.last_seen_at:
            device.last_seen_at = fix.recorded_at

        # 1. Denoise.
        filt = await self.ekf.process(
            device.device_id, fix.latitude, fix.longitude, fix.recorded_at, fix.speed_kmh, fix.altitude_m, fix.accuracy_m
        )
        lat, lon, matched = filt.filtered_lat, filt.filtered_lon, False

        # 2. Snap to road (only clean, in-order fixes feed the HMM window).
        if not (filt.is_outlier or filt.out_of_order):
            m = await self.matcher.match(device.device_id, lat, lon, fix.recorded_at, fix.accuracy_m or 15.0)
            lat, lon, matched = m.lat, m.lon, m.matched

        # 3. Persist.
        log = TelemetryLog(
            device_id=device.device_id,
            raw_location=from_shape(Point(fix.longitude, fix.latitude), srid=4326),
            filtered_location=from_shape(Point(lon, lat), srid=4326),
            speed_kmh=filt.estimated_speed_kmh,
            altitude_m=filt.filtered_altitude_m if filt.filtered_altitude_m is not None else fix.altitude_m,
            battery_level=fix.battery_level,
            temperature_c=fix.temperature_c,
            humidity_pct=fix.humidity_pct,
            is_offline_sync=fix.is_offline_sync,
            recorded_at=fix.recorded_at,
        )
        self.session.add(log)
        await self.session.flush()

        result = TelemetryResult(
            log_id=log.log_id,
            device_id=device.device_id,
            shipment_id=None,
            filtered_latitude=lat,
            filtered_longitude=lon,
            estimated_speed_kmh=round(filt.estimated_speed_kmh, 2),
            gps_outlier_rejected=filt.is_outlier,
            map_matched=matched,
            shipment_status=None,
            remaining_distance_km=None,
            predicted_eta=None,
            alerts=[],
        )

        assignment = await shipment_repo.active_shipment_for_device(self.session, device.device_id, fix.recorded_at)
        if assignment is None:
            return result
        shipment, _leg = assignment
        result.shipment_id = shipment.shipment_id

        events: list[AlertEvent] = []
        if not filt.out_of_order and shipment.status != ShipmentStatus.DELIVERED:
            # 4. Geofences & milestones.
            geo = await self.geofences.evaluate(shipment, lat, lon, fix.recorded_at, device.device_id)
            events += geo.events

            # 5. Anomalies.
            route_offset = (
                await self.geofences.distance_to_route_m(shipment, lat, lon) if shipment.planned_route is not None else None
            )
            anomaly = await self.anomalies.evaluate(
                shipment, lat, lon, filt.estimated_speed_kmh, fix.recorded_at, geo.inside,
                route_offset_m=route_offset, door_open=fix.door_open, device_id=device.device_id,
            )
            events += anomaly.events

            # 5b. Cold chain (premium add-on).
            if shipment.cold_chain_enabled and (fix.temperature_c is not None or fix.humidity_pct is not None):
                events += await self.cold_chain.evaluate(
                    shipment, fix.temperature_c, fix.humidity_pct, fix.recorded_at, lat, lon, device.device_id
                )

        # 6. Remaining distance & ETA.
        remaining = await self.geofences.remaining_distance(shipment, lat, lon)
        result.remaining_distance_km = None if remaining.best_km is None else round(remaining.best_km, 3)
        if shipment.status == ShipmentStatus.DELIVERED:
            shipment.predicted_eta = None
        elif remaining.best_km is not None and not filt.out_of_order:
            pending = await shipment_repo.customs_clearance_pending(self.session, shipment)
            pred = self.eta.predict_eta_minutes(
                remaining_distance_km=remaining.best_km,
                current_speed_kmh=filt.estimated_speed_kmh,
                avg_elevation_grade=estimate_avg_grade(filt.filtered_altitude_m, remaining.best_km),
                is_monsoon_season=is_monsoon_season(fix.recorded_at),
                customs_clearance_pending_flag=pending,
                now=fix.recorded_at,
            )
            shipment.predicted_eta = pred.predicted_eta
        result.predicted_eta = shipment.predicted_eta
        result.shipment_status = shipment.status
        result.alerts = [AlertEventRead.model_validate(e) for e in events]
        await self.session.flush()
        return result

    async def publish(self, result: TelemetryResult) -> None:
        """Broadcast to ``shipment:{id}:live`` (consumed by the WebSocket layer). Call after commit."""
        if result.shipment_id is None:
            return
        payload = {"type": "position", "at": datetime.now(timezone.utc).isoformat(), **result.model_dump(mode="json")}
        try:
            await self.redis.publish(LIVE_CHANNEL.format(shipment_id=result.shipment_id), json.dumps(payload))
        except Exception:  # noqa: BLE001 - live push must never fail ingestion
            logger.exception("live publish failed")

