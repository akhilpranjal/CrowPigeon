"""Create the server-side session table.

Kept in its own revision so an existing database can stamp 0001 and then run
just this step.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'sessions',
        sa.Column('key', sa.String(length=40), primary_key=True, nullable=False),
        sa.Column('data', sa.Text(), nullable=False),
        sa.Column('expire_date', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('sessions_expire_date_idx', 'sessions', ['expire_date'])


def downgrade():
    op.drop_index('sessions_expire_date_idx', table_name='sessions')
    op.drop_table('sessions')
