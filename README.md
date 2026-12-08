# CrowPigeon

![Home page](screenshots/home.png)
![Chat room](screenshots/room.png)
![Inbox](screenshots/inbox.png)
![Waiting screen](screenshots/waiting.png)

---

A real-time chat application built with [FastAPI](https://fastapi.tiangolo.com/). Users create password-protected rooms, and the room owner must approve every join request before a new member can see or send messages. Communication happens over [WebSockets](https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API), so messages appear instantly without page reloads.

There are no user accounts. Identity is tied to the browser session - pick a username, enter a room password, and you're in (once the owner says so). A [Celery](https://docs.celeryq.dev/) worker handles background housekeeping like pruning old messages, clearing inactive rooms, and expiring sessions.

## Techniques

- **Server-side sessions as identity** - the `sessionid` cookie holds an opaque key that maps to a row in the `sessions` table. Room ownership, membership checks, and message authorship all key off that key rather than a user model, so a session can be revoked server-side.
- **Owner-gated admission** - joining a room puts you in a `pending` state. The room owner sees an inbox badge (updated in real-time over WebSocket) and can approve or reject each request. The [waiting page](templates/waiting.html) auto-refreshes with `<meta http-equiv="refresh">` until the status changes.
- **Fully async database access** - routes and the WebSocket handler share one [SQLAlchemy](https://www.sqlalchemy.org/) async engine, so no database call ever blocks the event loop and no thread offloading is needed.
- **Real-time badge push** - when a new join request arrives, the handler publishes the updated pending count and every connected member receives it over their socket.
- **Pluggable realtime backend** - [`app/realtime.py`](app/realtime.py) provides an in-process broadcaster for single-worker development and a Redis pub/sub broadcaster for multi-worker deployments, selected by `REALTIME_BACKEND`.
- **WebSocket origin validation** - browsers do not apply CORS to WebSockets, so the handshake checks the `Origin` header against `ALLOWED_HOSTS` before accepting a cookie-authenticated socket.
- **CSRF token per session** - every state-changing form carries a token that is checked in constant time against the token stored in the session.
- **PBKDF2 password hashing with the standard library** - room passwords use `pbkdf2_sha256` with 1,200,000 iterations, verified in constant time. Existing hashes remain valid because the storage format is unchanged.
- **Client-side XSS prevention** - incoming chat messages are escaped with a manual `escapeHtml` function before being injected into the DOM, covering `&`, `<`, `>`, `"`, and `'`. Templates are rendered with Jinja2 autoescaping on.
- **CSS custom properties design system** - all colors, radii, and shadows are defined as [CSS custom properties](https://developer.mozilla.org/en-US/docs/Web/CSS/--*) in `:root`, making the dark theme easy to adjust or swap.
- **Responsive two-column layout** - the room view uses a [`grid-template-columns`](https://developer.mozilla.org/en-US/docs/Web/CSS/grid-template-columns) sidebar + chat panel layout that collapses to a single column below 980 px via a [`@media`](https://developer.mozilla.org/en-US/docs/Web/CSS/@media) query.
- **Declarative task registry** - [`app/worker.py`](app/worker.py) registers Celery tasks and their schedule in one place, so periodic cleanup needs no external cron job.
- **CSS `backdrop-filter` glassmorphism** - cards use [`backdrop-filter: blur()`](https://developer.mozilla.org/en-US/docs/Web/CSS/backdrop-filter) on a semi-transparent background to create a frosted-glass effect.
- **Keyframe micro-animations** - new chat messages fade in with a [`@keyframes`](https://developer.mozilla.org/en-US/docs/Web/CSS/@keyframes) slide-up animation, the inbox badge pulses on activity, and the waiting-page dots blink on a staggered delay.

## Technologies & Libraries

| Dependency | Role |
|---|---|
| [Python 3.12](https://www.python.org/) | Runtime environment |
| [FastAPI](https://fastapi.tiangolo.com/) | Web framework and routing |
| [Starlette](https://www.starlette.io/) | ASGI toolkit: middleware, sessions plumbing, static files, Jinja2 templates |
| [Uvicorn](https://www.uvicorn.org/) | ASGI server |
| [Jinja2](https://jinja.palletsprojects.com/) | Server-side HTML templates |
| [SQLAlchemy 2](https://www.sqlalchemy.org/) | ORM and async database access |
| [Alembic](https://alembic.sqlalchemy.org/) | Schema migrations |
| [psycopg (v3)](https://www.psycopg.org/psycopg3/) | PostgreSQL driver, used by both the async app and sync workers |
| [Celery](https://docs.celeryq.dev/) + [Celery Beat](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html) | Background jobs and their schedule |
| [Redis](https://redis.io/) (via [redis-py](https://github.com/redis/redis-py)) | Celery broker and realtime pub/sub |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | Loads `.env` variables into `os.environ` |
| [websockets](https://github.com/python-websockets/websockets) | WebSocket protocol handler for Uvicorn |

## Project Structure

```
CrowPigeon/
├── app/
│   ├── main.py          # ASGI app, middleware order, startup/shutdown
│   ├── config.py        # Environment configuration
│   ├── db.py            # Async engine (web) + sync engine (Celery)
│   ├── models.py        # Room, Message, RoomMember, Session
│   ├── routes.py        # HTTP pages and owner actions
│   ├── websockets.py    # Chat socket, membership checks, message fan-out
│   ├── sessions.py      # Server-side session store + middleware
│   ├── security.py      # Password hashing and CSRF helpers
│   ├── realtime.py      # In-process and Redis broadcasters
│   ├── middleware.py    # Security headers and trailing-slash redirects
│   ├── templating.py    # Shared Jinja2 environment
│   ├── worker.py        # Celery app and beat schedule
│   └── tasks.py         # Housekeeping jobs
├── alembic/
│   └── versions/        # 0001 initial tables, 0002 sessions
├── templates/           # Jinja2 templates (base, home, room, inbox, waiting)
├── static/
│   └── chat/            # CSS design system
├── screenshots/         # App screenshots
├── run.py               # Launcher (also fixes the Windows event loop)
├── alembic.ini
└── requirements.txt
```

## Running It

```bash
python -m venv myvenv
myvenv\Scripts\activate          # Windows
# source myvenv/bin/activate     # macOS / Linux

pip install -r requirements.txt
alembic upgrade head

python run.py                    # http://127.0.0.1:8000
python run.py --reload           # auto-reload while developing
```

Background jobs (optional, needs Redis running):

```bash
celery -A app.worker.celery_app worker --loglevel=info --pool=solo   # drop --pool=solo on Linux
celery -A app.worker.celery_app beat --loglevel=info
```

> **Windows note:** `uvicorn app.main:app` on its own selects a Proactor event loop, which psycopg's async driver cannot use. Start the app with `python run.py` instead. `uvicorn app.main:app --reload` also works. On Linux both are fine.

## Environment Variables

The app reads all config from environment variables (with sane defaults for local development). See [`app/config.py`](app/config.py) for the full list.

| Variable | Purpose | Default |
|---|---|---|
| `DEBUG` | Verbose logging and secure-cookie switch | `False` |
| `ALLOWED_HOSTS` | Comma-separated hostnames accepted by HTTP and WebSocket | `localhost,127.0.0.1` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection | `postgres` / `localhost:5432` |
| `DB_SSLMODE` | PostgreSQL SSL mode | `require` |
| `REALTIME_BACKEND` | `local` (one process, no Redis) or `redis` (shared across workers) | `local` |
| `CHANNEL_LAYER_BACKEND` | Legacy alias: `redis` still enables the Redis backend | unset |
| `REDIS_URL` | Redis connection string | `redis://127.0.0.1:6379/0` |
| `CELERY_BROKER_URL` | Celery broker | `REDIS_URL` |
| `SESSION_COOKIE_AGE` | Session lifetime in seconds (sliding) | `86400` |

On a multi-worker deployment, set `REALTIME_BACKEND=redis` so every worker shares the same rooms.

## Database Migrations

```bash
alembic upgrade head                              # apply migrations
alembic revision --autogenerate -m "add table"    # create a new revision
alembic current                                   # show the applied revision
```

Revision `0001` creates the three chat tables and `0002` adds `sessions`.

## Background Jobs

Scheduled by Celery Beat in [`app/worker.py`](app/worker.py):

| Task | Schedule | What it does |
|---|---|---|
| `delete_old_messages` | hourly | Deletes messages older than 7 days |
| `delete_inactive_rooms` | hourly at :30 | Deletes rooms with no message activity in 48 hours |
| `delete_expired_sessions` | daily at 03:00 | Deletes expired session rows |

Nothing runs unless the worker and beat processes are started.

## License

MIT
