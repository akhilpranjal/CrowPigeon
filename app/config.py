"""Application configuration, loaded from environment variables.

All settings are read once at import time. `.env` is loaded from the project
root when present, so local development needs no extra setup.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / 'templates'
STATIC_DIR = BASE_DIR / 'static'

load_dotenv(BASE_DIR / '.env')


def _flag(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {'1', 'true', 'yes', 'on'}


def _list(name, default):
    return [item.strip() for item in os.getenv(name, default).split(',') if item.strip()]


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

DEBUG = _flag('DEBUG')
ALLOWED_HOSTS = _list('ALLOWED_HOSTS', 'localhost,127.0.0.1')

# Render exposes the service's public hostname in RENDER_EXTERNAL_HOSTNAME.
# Accept it automatically so a missing ALLOWED_HOSTS entry cannot reject
# real traffic (HTTP) or WebSocket connections (Origin check).
_render_host = os.getenv('RENDER_EXTERNAL_HOSTNAME', '').strip()
if _render_host and _render_host.lower() not in {host.lower() for host in ALLOWED_HOSTS}:
    ALLOWED_HOSTS.append(_render_host)

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

DB_NAME = os.getenv('DB_NAME', 'postgres')
DB_USER = os.getenv('DB_USER', 'postgres')
DB_PASSWORD = os.getenv('DB_PASSWORD', '')
DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_PORT = int(os.getenv('DB_PORT', '5432') or 5432)
DB_SSLMODE = os.getenv('DB_SSLMODE', 'require')


def database_url(driver='postgresql+psycopg'):
    """Build a SQLAlchemy URL for the configured PostgreSQL database.

    The psycopg driver serves both the async engine and the sync engine used
    by Celery workers, so only one driver package is needed.
    """
    return URL.create(
        drivername=driver,
        username=DB_USER or None,
        password=DB_PASSWORD or None,
        host=DB_HOST or None,
        port=DB_PORT or None,
        database=DB_NAME or None,
        query={'sslmode': DB_SSLMODE},
    )


# ---------------------------------------------------------------------------
# Redis / realtime
# ---------------------------------------------------------------------------

REDIS_URL = os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0')
if REDIS_URL.startswith('rediss://') and 'ssl_cert_reqs' not in REDIS_URL:
    separator = '&' if '?' in REDIS_URL else '?'
    REDIS_URL = f'{REDIS_URL}{separator}ssl_cert_reqs=none'


def _realtime_backend():
    """Pick the WebSocket fan-out backend.

    "local" keeps everything in-process (single worker, no Redis required).
    "redis" uses Redis pub/sub so several workers can share a room.

    `CHANNEL_LAYER_BACKEND=redis` is still honoured so existing deployments do
    not need to change their configuration.
    """
    explicit = os.getenv('REALTIME_BACKEND', '').strip().lower()
    if explicit in {'local', 'redis'}:
        return explicit
    if os.getenv('CHANNEL_LAYER_BACKEND', '').strip().lower() == 'redis':
        return 'redis'
    return 'local'


REALTIME_BACKEND = _realtime_backend()

# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

SESSION_COOKIE_NAME = 'sessionid'
SESSION_COOKIE_AGE = int(os.getenv('SESSION_COOKIE_AGE', '86400'))
SESSION_COOKIE_SECURE = not DEBUG

# ---------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------

CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', REDIS_URL)
