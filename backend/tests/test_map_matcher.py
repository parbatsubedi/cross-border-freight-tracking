import uuid
from datetime import datetime, timedelta, timezone

import httpx

from app.services.algorithms.map_matcher import MapMatcher

T0 = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)


async def _feed(matcher, dev, n=3):
    r = None
    for k in range(n):
        r = await matcher.match(dev, 28.11 + k * 1e-4, 85.29, T0 + timedelta(seconds=5 * k))
    return r


async def test_falls_back_when_osrm_disabled(redis):
    r = await _feed(MapMatcher(redis, base_url=""), uuid.uuid4())
    assert not r.matched and r.lat == 28.11 + 2e-4


async def test_snaps_to_osrm_tracepoint(redis):
    def handler(request: httpx.Request) -> httpx.Response:
        assert "/match/v1/driving/" in request.url.path
        n = request.url.path.rsplit("/", 1)[-1].count(";") + 1
        tps = [{"location": [85.2905, 28.1102], "name": "Pasang Lhamu Highway", "distance": 12.0, "matchings_index": 0}] * n
        return httpx.Response(200, json={"code": "Ok", "tracepoints": tps, "matchings": [{"confidence": 0.93}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    r = await _feed(MapMatcher(redis, base_url="http://osrm.test", client=client), uuid.uuid4())
    await client.aclose()
    assert r.matched and r.lat == 28.1102 and r.lon == 85.2905
    assert r.confidence == 0.93 and r.road_name == "Pasang Lhamu Highway"


async def test_unreachable_osrm_sets_cooldown(redis):
    def handler(request):
        raise httpx.ConnectError("connection refused")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    matcher = MapMatcher(redis, base_url="http://osrm.test", client=client)
    r = await _feed(matcher, uuid.uuid4())
    await client.aclose()
    assert not r.matched
    assert await redis.exists(MapMatcher.DOWN_KEY)
