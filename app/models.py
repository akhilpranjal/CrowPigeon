"""SQLAlchemy models.

The table names and columns deliberately match the ones the application has
always used (`chat_room`, `chat_message`, `chat_roommember`), so existing data
keeps working without a copy. `sessions` is new and holds server-side session
data.
"""

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Room(Base):
    """A password-protected chat room created by a session owner."""

    __tablename__ = 'chat_room'

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    password: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_session: Mapped[str] = mapped_column(String(255), nullable=False)


class Message(Base):
    """A single chat message belonging to a room."""

    __tablename__ = 'chat_message'
    __table_args__ = (Index('chat_message_room_id_5e7d8d78', 'room_id'),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    room_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey('chat_room.id', name='chat_message_room_id_5e7d8d78_fk_chat_room_id'),
        nullable=False,
    )
    user: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )


class RoomMember(Base):
    """Tracks a user's membership request and approval status for a room."""

    __tablename__ = 'chat_roommember'
    __table_args__ = (Index('chat_roommember_room_id_db53f589', 'room_id'),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    room_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey('chat_room.id', name='chat_roommember_room_id_db53f589_fk_chat_room_id'),
        nullable=False,
    )
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    session_key: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default='pending')
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )

    # Loaded eagerly so templates can use `member.room` without lazy IO.
    room: Mapped[Room] = relationship(lazy='selectin')


class Session(Base):
    """Server-side session: an opaque key mapping to a JSON payload."""

    __tablename__ = 'sessions'
    __table_args__ = (Index('sessions_expire_date_idx', 'expire_date'),)

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    data: Mapped[str] = mapped_column(Text, nullable=False, default='{}')
    expire_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
