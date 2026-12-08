"""Server-side sessions.

Identity in this app *is* the session key: room ownership and membership are
stored against it. The key therefore has to be an opaque value the server can
revoke, which is why sessions live in the `sessions` table rather than in a
signed cookie.

The cookie name and sliding expiry are the ones the app has always used, so
browsers that already hold a `sessionid` keep their session.
"""

import json
import secrets
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie

from . import config
from .db import SessionLocal
from .models import Session as SessionRow


class SessionData:
    """A small dict-like object exposed as `request.state.session`."""

    def __init__(self, key, data=None, is_new=False):
        self.key = key
        self._data = dict(data or {})
        self.is_new = is_new
        self.dirty = is_new

    @property
    def session_key(self):
        return self.key

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __getitem__(self, key):
        return self._data[key]

    def __contains__(self, key):
        return key in self._data

    def __setitem__(self, key, value):
        if self._data.get(key) != value:
            self._data[key] = value
            self.dirty = True

    def pop(self, key, default=None):
        if key in self._data:
            del self._data[key]
            self.dirty = True
            return True
        return False

    def flush(self):
        """Empty the session (used when the client's state is no longer valid)."""
        if self._data:
            self._data.clear()
            self.dirty = True


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def _now():
    return datetime.now(timezone.utc)


def _new_key():
    # 32 URL-safe characters, same shape as the keys used before.
    return secrets.token_urlsafe(24)


def _parse_cookie(header):
    if not header:
        return None
    try:
        jar = SimpleCookie(header)
    except Exception:
        return None
    morsel = jar.get(config.SESSION_COOKIE_NAME)
    return morsel.value if morsel else None


def _decode(raw):
    try:
        data = json.loads(raw or '{}')
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


async def load_session(db, cookie_value):
    """Load the session for a cookie value, or start a fresh one."""
    if cookie_value:
        row = await db.get(SessionRow, cookie_value)
        if row is not None:
            if row.expire_date > _now():
                return SessionData(row.key, _decode(row.data))
            await db.delete(row)
            await db.commit()
    return SessionData(_new_key(), is_new=True)


async def save_session(db, session):
    """Persist the session payload and slide its expiry forward."""
    expire_date = _now() + timedelta(seconds=config.SESSION_COOKIE_AGE)
    payload = json.dumps(session._data)

    row = await db.get(SessionRow, session.key)
    if row is None:
        db.add(SessionRow(key=session.key, data=payload, expire_date=expire_date))
    else:
        row.data = payload
        row.expire_date = expire_date
    await db.commit()


def build_cookie(key):
    parts = [
        f'{config.SESSION_COOKIE_NAME}={key}',
        'Path=/',
        f'Max-Age={config.SESSION_COOKIE_AGE}',
        'HttpOnly',
        'SameSite=Lax',
    ]
    if config.SESSION_COOKIE_SECURE:
        parts.append('Secure')
    return '; '.join(parts)


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

class SessionMiddleware:
    """Attach `state.db` and `state.session` to HTTP requests.

    Runs for every request except static files. The database session it opens
    is reused by the route handlers and closed here, and the cookie is written
    as the response starts.
    """

    STATIC_PREFIX = '/static/'

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['path'].startswith(self.STATIC_PREFIX):
            await self.app(scope, receive, send)
            return

        cookie_header = ''
        for name, value in scope.get('headers', []):
            if name == b'cookie':
                cookie_header = value.decode('latin-1')
                break

        async with SessionLocal() as db:
            session = await load_session(db, _parse_cookie(cookie_header))

            state = scope.setdefault('state', {})
            state['db'] = db
            state['session'] = session

            async def send_wrapper(message):
                if message['type'] == 'http.response.start':
                    await save_session(db, session)
                    message.setdefault('headers', []).append(
                        (b'set-cookie', build_cookie(session.key).encode('latin-1'))
                    )
                await send(message)

            try:
                await self.app(scope, receive, send_wrapper)
            except BaseException:
                try:
                    await db.rollback()
                except Exception:
                    pass
                raise
