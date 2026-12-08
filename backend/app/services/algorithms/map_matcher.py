"""Hidden Markov Model map matching via OSRM ``/match``.

OSRM implements the Newson & Krumm (2009) HMM: hidden states are candidate road
segments near each fix, emission probabilities decay with the (Gaussian) distance
from fix to segment, and transition probabilities decay with the difference between
the great-circle and the routed distance between consecutive candidates. The Viterbi
path gives the most likely road sequence, which snaps drifting mountain-highway fixes
onto the actual Pasang Lhamu / Araniko carriageway.

Because the HMM needs context, a sliding window of the device's last few EKF-filtered
points is kept in Redis and sent with every request; only the snapped position of the
newest point is used.

If OSRM is not configured or unreachable (typical during local phone testing), the
service degrades gracefully to the EKF output and backs off for a cooldown period so
telemetry ingestion latency is not hurt by repeated timeouts.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

import httpx
from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)

_http_client: httpx.AsyncClient | None = None


def get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=settings.OSRM_TIMEOUT_SECONDS)
    return _http_client


async def close_http_client() -> None:
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None


@dataclass(frozen=True)
class MatchResult:
    lat: float
    lon: float
    matched: bool
    confidence: float | None = None
    road_name: str | None = None
    snap_distance_m: float | None = None


class MapMatcher:
    TRACE_KEY = "mapmatch:trace:{device_id}"
    DOWN_KEY = "osrm:unavailable"
    WINDOW = 6
    TRACE_TTL_SECONDS = 3600

    def __init__(self, redis: Redis, base_url: str | None = None, client: httpx.AsyncClient | None = None) -> None:
        self.redis = redis
        self.base_url = (settings.OSRM_BASE_URL if base_url is None else base_url).rstrip("/")
        self._client = client

    @property
    def client(self) -> httpx.AsyncClient:
        return self._client or get_http_client()

    async def _push_trace(self, device_id: uuid.UUID, lat: float, lon: float, t: datetime, sigma_m: float) -> list[dict]:
        key = self.TRACE_KEY.format(device_id=device_id)
        point = json.dumps({"lat": lat, "lon": lon, "t": int(t.timestamp()), "r": sigma_m})
        pipe = self.redis.pipeline()
        pipe.rpush(key, point)
        pipe.ltrim(key, -self.WINDOW, -1)
        pipe.expire(key, self.TRACE_TTL_SECONDS)
        pipe.lrange(key, 0, -1)
        *_, items = await pipe.execute()
        trace = [json.loads(i) for i in items]
        # OSRM requires strictly increasing timestamps; keep only the monotone suffix.
        clean: list[dict] = []
        for p in trace:
            if clean and p["t"] <= clean[-1]["t"]:
                clean = []
            clean.append(p)
        return clean

    async def match(
        self, device_id: uuid.UUID, lat: float, lon: float, recorded_at: datetime, sigma_m: float = 15.0
    ) -> MatchResult:
        fallback = MatchResult(lat=lat, lon=lon, matched=False)
        trace = await self._push_trace(device_id, lat, lon, recorded_at, sigma_m)

        if not self.base_url or len(trace) < 2 or await self.redis.exists(self.DOWN_KEY):
            return fallback

        coords = ";".join(f"{p['lon']:.6f},{p['lat']:.6f}" for p in trace)
        params = {
            "timestamps": ";".join(str(p["t"]) for p in trace),
            # Search radius ~3 sigma, clamped to OSRM's sensible range.
            "radiuses": ";".join(f"{min(max(p['r'] * 3, 10), 100):.0f}" for p in trace),
            "geometries": "geojson",
            "overview": "false",
            "annotations": "false",
            "gaps": "ignore",
            "tidy": "true",
        }
        url = f"{self.base_url}/match/v1/driving/{coords}"
        try:
            resp = await self.client.get(url, params=params)
        except httpx.HTTPError as exc:
            logger.warning("OSRM unreachable (%s); using EKF output for %ss", exc, settings.OSRM_RETRY_COOLDOWN_SECONDS)
            await self.redis.set(self.DOWN_KEY, "1", ex=settings.OSRM_RETRY_COOLDOWN_SECONDS)
            return fallback

        if resp.status_code != 200:
            # 400 NoMatch etc. is a per-trace outcome, not an outage: no cooldown.
            return fallback
        data = resp.json()
        if data.get("code") != "Ok":
            return fallback

        tracepoints = data.get("tracepoints") or []
        last = tracepoints[-1] if tracepoints else None
        if not last:
            return fallback

        snapped_lon, snapped_lat = last["location"]
        confidence = None
        idx = last.get("matchings_index")
        matchings = data.get("matchings") or []
        if idx is not None and idx < len(matchings):
            confidence = matchings[idx].get("confidence")
        return MatchResult(
            lat=snapped_lat,
            lon=snapped_lon,
            matched=True,
            confidence=confidence,
            road_name=last.get("name") or None,
            snap_distance_m=last.get("distance"),
        )
