"""Background housekeeping tasks, executed by Celery workers.

Scheduling lives in `app.worker.celery_app.conf.beat_schedule`.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select

from .db import SyncSessionLocal
from .models import Message, Room, RoomMember
from .models import Session as SessionRow
from .worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name='app.tasks.delete_old_messages')
def delete_old_messages():
    """Delete chat messages older than 7 days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    with SyncSessionLocal() as session:
        result = session.execute(delete(Message).where(Message.timestamp < cutoff))
        session.commit()
        count = result.rowcount or 0
    logger.info('Deleted %d old messages', count)
    return count


@celery_app.task(name='app.tasks.delete_inactive_rooms')
def delete_inactive_rooms():
    """Delete rooms with no message activity in the last 48 hours."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=48)

    with SyncSessionLocal() as session:
        last_message = func.max(Message.timestamp)
        stmt = (
            select(Room.id)
            .outerjoin(Message, Message.room_id == Room.id)
            .group_by(Room.id)
            .having(or_(last_message < cutoff, last_message.is_(None)))
        )
        room_ids = list(session.scalars(stmt))
        if not room_ids:
            return 0

        # The foreign keys have no ON DELETE CASCADE, so remove children first.
        session.execute(delete(Message).where(Message.room_id.in_(room_ids)))
        session.execute(delete(RoomMember).where(RoomMember.room_id.in_(room_ids)))
        session.execute(delete(Room).where(Room.id.in_(room_ids)))
        session.commit()

    logger.info('Deleted %d inactive rooms', len(room_ids))
    return len(room_ids)


@celery_app.task(name='app.tasks.delete_expired_sessions')
def delete_expired_sessions():
    """Drop session rows that are past their expiry."""
    now = datetime.now(timezone.utc)
    with SyncSessionLocal() as session:
        result = session.execute(delete(SessionRow).where(SessionRow.expire_date <= now))
        session.commit()
        count = result.rowcount or 0
    logger.info('Deleted %d expired sessions', count)
    return count
