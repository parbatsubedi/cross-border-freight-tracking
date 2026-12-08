"""WebSocket relay tests.

Starlette's TestClient runs the app on its own event loop in a thread, so these tests use
committed data (cleaned up afterwards) and dependencies that create their own connections.
"""

import asyncio
import json
import uuid

import pytest
import redis as sync_redis
from redis.asyncio import Redis
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.database import get_db, get_redis
from app.core.security import create_access_token, hash_password
from app.main import api_v1, app
from app.models import Company, CompanyType, Shipment, User, UserRole
from app.services.tracking_pipeline import LIVE_CHANNEL
from tests.conftest import TEST_REDIS_URL


async def _make_world():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    tag = uuid.uuid4().hex[:8]
    async with AsyncSession(engine, expire_on_commit=False) as s:
        co = Company(name=f"WS Co {tag}", pan_vat_no=str(uuid.uuid4().int)[:9], company_type=CompanyType.IMPORTER)
        other = Company(name=f"WS Other {tag}", pan_vat_no=str(uuid.uuid4().int)[:9], company_type=CompanyType.IMPORTER)
        s.add_all([co, other])
        await s.flush()
        owner = User(full_name="WS Owner", phone_number=f"+97797{int(tag, 16) % 10**8:08d}", password_hash=hash_password("x" * 8),
                     role=UserRole.SME_OWNER, company_id=co.company_id)
        outsider = User(full_name="WS Out", phone_number=f"+97796{int(tag, 16) % 10**8:08d}", password_hash=hash_password("x" * 8),
                        role=UserRole.SME_OWNER, company_id=other.company_id)
        shp = Shipment(importer_id=co.company_id, tracking_code=f"WSS-CN-{tag.upper()}", cargo_description="ws",
                       origin_name="a", destination_name="b")
        s.add_all([owner, outsider, shp])
        await s.commit()
        ids = (co.company_id, other.company_id, owner, outsider, shp.shipment_id)
    await engine.dispose()
    return ids


async def _cleanup(company_ids, shipment_id):
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    async with AsyncSession(engine) as s:
        await s.execute(delete(Shipment).where(Shipment.shipment_id == shipment_id))
        await s.execute(delete(User).where(User.company_id.in_(company_ids)))
        await s.execute(delete(Company).where(Company.company_id.in_(company_ids)))
        await s.commit()
    await engine.dispose()


@pytest.fixture
def ws_world():
    co, other, owner, outsider, sid = asyncio.run(_make_world())

    async def _db():
        engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
        async with AsyncSession(engine, expire_on_commit=False) as s:
            yield s
        await engine.dispose()

    async def _redis():
        client = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
        try:
            yield client
        finally:
            await client.aclose()

    api_v1.dependency_overrides[get_db] = _db
    api_v1.dependency_overrides[get_redis] = _redis
    yield {"owner": owner, "outsider": outsider, "shipment_id": sid}
    api_v1.dependency_overrides.clear()
    asyncio.run(_cleanup([co, other], sid))


def _token(user) -> str:
    return create_access_token(user.user_id, user.role.value)[0]


def test_shipment_channel_relays_updates(ws_world):
    sid = ws_world["shipment_id"]
    pub = sync_redis.Redis.from_url(TEST_REDIS_URL)
    with TestClient(app) as client:
        with client.websocket_connect(f"/api/v1/ws/shipments/{sid}?token={_token(ws_world['owner'])}") as ws:
            assert ws.receive_json()["type"] == "subscribed"
            pub.publish(LIVE_CHANNEL.format(shipment_id=sid), json.dumps({"type": "position", "shipment_id": str(sid)}))
            assert ws.receive_json() == {"type": "position", "shipment_id": str(sid)}


def test_alert_feed_filters_by_scope_and_alerts(ws_world):
    sid = str(ws_world["shipment_id"])
    pub = sync_redis.Redis.from_url(TEST_REDIS_URL)
    with TestClient(app) as client:
        with client.websocket_connect(f"/api/v1/ws/alerts?token={_token(ws_world['owner'])}") as ws:
            assert ws.receive_json()["type"] == "subscribed"
            other = str(uuid.uuid4())
            pub.publish(LIVE_CHANNEL.format(shipment_id=other), json.dumps({"shipment_id": other, "alerts": [{"x": 1}]}))
            pub.publish(LIVE_CHANNEL.format(shipment_id=sid), json.dumps({"shipment_id": sid, "alerts": []}))
            pub.publish(LIVE_CHANNEL.format(shipment_id=sid), json.dumps({"shipment_id": sid, "alerts": [{"y": 2}]}))
            assert ws.receive_json() == {"shipment_id": sid, "alerts": [{"y": 2}]}


def test_rejects_bad_token_and_foreign_shipment(ws_world):
    sid = ws_world["shipment_id"]
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(f"/api/v1/ws/shipments/{sid}?token=garbage") as ws:
                ws.receive_json()
        assert exc.value.code == 4401
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(f"/api/v1/ws/shipments/{sid}?token={_token(ws_world['outsider'])}") as ws:
                ws.receive_json()
        assert exc.value.code == 4404
