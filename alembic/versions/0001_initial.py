"""Create the chat tables.

These are the tables the application has always used. Columns, nullability,
index names and foreign keys match the existing schema exactly, so on a
database that already contains them this revision should be *stamped* rather
than run:

    alembic stamp 0001
    alembic upgrade head

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'chat_room',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('password', sa.String(length=255), nullable=False),
        sa.Column('owner_session', sa.String(length=255), nullable=False),
    )

    op.create_table(
        'chat_message',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column('user', sa.String(length=100), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('room_id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ['room_id'], ['chat_room.id'],
            name='chat_message_room_id_5e7d8d78_fk_chat_room_id',
            deferrable=True, initially='DEFERRED',
        ),
    )
    op.create_index('chat_message_room_id_5e7d8d78', 'chat_message', ['room_id'])

    op.create_table(
        'chat_roommember',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column('username', sa.String(length=100), nullable=False),
        sa.Column('session_key', sa.String(length=255), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('room_id', sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ['room_id'], ['chat_room.id'],
            name='chat_roommember_room_id_db53f589_fk_chat_room_id',
            deferrable=True, initially='DEFERRED',
        ),
    )
    op.create_index('chat_roommember_room_id_db53f589', 'chat_roommember', ['room_id'])


def downgrade():
    op.drop_index('chat_roommember_room_id_db53f589', table_name='chat_roommember')
    op.drop_table('chat_roommember')
    op.drop_index('chat_message_room_id_5e7d8d78', table_name='chat_message')
    op.drop_table('chat_message')
    op.drop_table('chat_room')
