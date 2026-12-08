"""ASGI entry point.

    uvicorn app.main:app --reload
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from . import config
from .db import engine
from .middleware import AppendSlashMiddleware, SecurityHeadersMiddleware
from .realtime import close_broadcaster, get_broadcaster
from .routes import router as http_router
from .sessions import SessionMiddleware
from .websockets import router as websocket_router

logging.basicConfig(
    level=logging.DEBUG if config.DEBUG else logging.INFO,
    format='%(asctime)s %(levelname)s %(name)s: %(message)s',
)


@asynccontextmanager
async def lifespan(app):
    await get_broadcaster().start()
    try:
        yield
    finally:
        await close_broadcaster()
        await engine.dispose()


app = FastAPI(
    title='CrowPigeon',
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# Added last = outermost. TrustedHost rejects bad hosts before anything else;
# the session layer sits closest to the routes.
app.add_middleware(SessionMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(AppendSlashMiddleware)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=config.ALLOWED_HOSTS,
    www_redirect=False,
)

app.mount('/static', StaticFiles(directory=str(config.STATIC_DIR)), name='static')

app.include_router(http_router)
app.include_router(websocket_router)
