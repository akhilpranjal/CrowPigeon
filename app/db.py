"""Database engines and session factories.

The web app uses the async engine; Celery workers use the sync engine. Both
point at the same PostgreSQL database and share the same models.
"""

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from . import config

engine = create_async_engine(
    config.database_url(),
    pool_pre_ping=True,
    pool_recycle=300,
)

SessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
    autoflush=False,
)

sync_engine = create_engine(
    config.database_url(),
    pool_pre_ping=True,
    pool_recycle=300,
)

SyncSessionLocal = sessionmaker(
    sync_engine,
    expire_on_commit=False,
    autoflush=False,
)
