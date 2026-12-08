"""WebSocket live tracking.

The telemetry pipeline publishes every processed fix (and any alerts it raised) to the Redis
channel ``shipment:{id}:live``. These endpoints relay those messages to browsers:

* ``/ws/shipments/{shipment_id}?token=<jwt>`` — every update of one shipment (live map).
* ``/ws/alerts?token=<jwt>`` — only updates carrying alerts, for all shipments the user may see
  (dashboard notifications).

Browsers cannot set an ``Authorization`` header on WebSockets, so the JWT is passed as a query
parameter. Close codes: 4401 invalid token, 4404 shipment not visible.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbSession, RedisClient
from app.core.security import decode_access_token
from app.models import Shipment, User
from app.repositories.shipments import get_scoped, scope_clause
from app.services.tracking_pipeline import LIVE_CHANNEL

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ws", tags=["Live (WebSocket)"])

CLOSE_UNAUTHORIZED = 4401
CLOSE_NOT_FOUND = 4404
PING_SECONDS = 25


async def _authenticate(db: AsyncSession, token: str) -> User | None:
    user_id = decode_access_token(token)
    return await db.get(User, user_id) if user_id else None


async def _relay(websocket: WebSocket, redis: Redis, *, channel: str | None = None, pattern: str | None = None,
                 accept_message=None) -> None:
    """Forward pub/sub messages to the socket until the client disconnects."""
    pubsub = redis.pubsub()
    if channel:
        await pubsub.subscribe(channel)
    if pattern:
        await pubsub.psubscribe(pattern)
    await websocket.send_json({"type": "subscribed", "channel": channel or pattern})

    async def pump() -> None:
        loop = asyncio.get_running_loop()
        last_sent = loop.time()
        while True:
            # None means "nothing yet" *or* a swallowed subscribe confirmation, so track idle time explicitly.
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg is not None:
                data = json.loads(msg["data"])
                if accept_message is None or await accept_message(data):
                    await websocket.send_json(data)
                    last_sent = loop.time()
            elif loop.time() - last_sent >= PING_SECONDS:
                await websocket.send_json({"type": "ping"})
                last_sent = loop.time()

    async def drain_client() -> None:
        while True:  # clients may send anything (e.g. "ping"); we only watch for disconnects
            await websocket.receive_text()

    tasks = [asyncio.create_task(pump()), asyncio.create_task(drain_client())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            exc = t.exception()
            if exc and not isinstance(exc, WebSocketDisconnect):
                logger.warning("live relay ended: %r", exc)
    finally:
        for t in tasks:
            t.cancel()
        with contextlib.suppress(Exception):
            await pubsub.aclose()


@router.websocket("/shipments/{shipment_id}")
async def shipment_live(
    websocket: WebSocket, shipment_id: uuid.UUID, db: DbSession, redis: RedisClient, token: str = Query(...)
) -> None:
    user = await _authenticate(db, token)
    if user is None:
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return
    visible = await get_scoped(db, user, shipment_id) is not None
    await db.close()  # do not hold a DB connection for the socket's lifetime
    if not visible:
        await websocket.close(code=CLOSE_NOT_FOUND)
        return
    await websocket.accept()
    await _relay(websocket, redis, channel=LIVE_CHANNEL.format(shipment_id=shipment_id))


@router.websocket("/alerts")
async def alerts_live(websocket: WebSocket, db: DbSession, redis: RedisClient, token: str = Query(...)) -> None:
    user = await _authenticate(db, token)
    if user is None:
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return
    visible: set[str] = {
        str(i) for i in (await db.scalars(select(Shipment.shipment_id).where(scope_clause(user)))).all()
    }
    await db.close()
    await websocket.accept()

    async def accept(data: dict) -> bool:
        return bool(data.get("alerts")) and data.get("shipment_id") in visible

    await _relay(websocket, redis, pattern=LIVE_CHANNEL.format(shipment_id="*"), accept_message=accept)
