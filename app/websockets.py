"""Real-time chat over WebSockets.

A connection is accepted only when the session is valid, the room matches, and
the session has been approved by the room owner. Incoming messages are stored
and then published to the room, so every member (including the sender)
receives them through the same path.
"""

import asyncio
import contextlib
import json
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from . import config
from .db import SessionLocal
from .models import Message, RoomMember
from .models import Session as SessionRow
from .realtime import get_broadcaster

logger = logging.getLogger(__name__)

router = APIRouter()


def origin_allowed(origin):
    """Reject cross-site WebSocket handshakes.

    Browsers do not apply CORS to WebSockets, so a cookie-authenticated socket
    must check the Origin header itself.
    """
    if '*' in config.ALLOWED_HOSTS:
        return True
    if not origin:
        return False
    host = urlparse(origin).hostname
    if not host:
        return False
    return host.lower() in {allowed.lower() for allowed in config.ALLOWED_HOSTS}


async def load_scope(session_key):
    """Return (room_id, username) for an approved session, or None."""
    if not session_key:
        return None

    async with SessionLocal() as db:
        row = await db.get(SessionRow, session_key)
        if row is None or row.expire_date <= datetime.now(timezone.utc):
            return None

        try:
            data = json.loads(row.data or '{}')
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None

        room_id = data.get('room_id')
        username = data.get('username')
        if not room_id or not username:
            return None

        approved = await db.scalar(
            select(RoomMember.id).where(
                RoomMember.room_id == room_id,
                RoomMember.session_key == session_key,
                RoomMember.status == 'approved',
            )
        )
        if approved is None:
            return None

    return room_id, username


async def save_message(room_id, username, content):
    async with SessionLocal() as db:
        message = Message(room_id=room_id, user=username, content=content)
        db.add(message)
        await db.commit()
        return message.timestamp


@router.websocket('/ws/chat/')
async def chat_socket(websocket: WebSocket):
    if not origin_allowed(websocket.headers.get('origin')):
        await websocket.close(code=1008)
        return

    session_key = websocket.cookies.get(config.SESSION_COOKIE_NAME)
    scope = await load_scope(session_key)
    if scope is None:
        await websocket.close(code=1008)
        return

    room_id, username = scope
    await websocket.accept()

    broadcaster = get_broadcaster()
    subscription = broadcaster.subscribe(room_id)
    await subscription.start()

    async def forward():
        try:
            while True:
                payload = await subscription.get()
                await websocket.send_text(json.dumps(payload))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug('Forward loop ended for room %s', room_id, exc_info=True)

    forward_task = asyncio.create_task(forward())

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(payload, dict):
                continue

            content = payload.get('message')
            if not isinstance(content, str) or not content.strip():
                continue

            timestamp = await save_message(room_id, username, content)
            await broadcaster.publish(room_id, {
                'message': content,
                'username': username,
                'timestamp': timestamp.strftime('%H:%M') if timestamp else None,
            })
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception('WebSocket error for room %s', room_id)
    finally:
        forward_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await forward_task
        await subscription.aclose()
