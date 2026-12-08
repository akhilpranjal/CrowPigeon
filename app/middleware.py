"""Small ASGI middlewares that are not part of Starlette."""

from starlette.responses import RedirectResponse


class SecurityHeadersMiddleware:
    """Add the basic hardening headers the app has always sent."""

    HEADERS = (
        (b'x-content-type-options', b'nosniff'),
        (b'x-frame-options', b'DENY'),
        (b'referrer-policy', b'same-origin'),
    )

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message):
            if message['type'] == 'http.response.start':
                message.setdefault('headers', []).extend(self.HEADERS)
            await send(message)

        await self.app(scope, receive, send_wrapper)


class AppendSlashMiddleware:
    """Redirect `/room` to `/room/` for the public pages.

    The routes are defined with trailing slashes (the URLs people already have
    bookmarked), so a bare path needs an explicit redirect.
    """

    PATHS = ('/room', '/waiting', '/inbox', '/leave')

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope['type'] == 'http'
            and scope['method'] in {'GET', 'HEAD'}
            and scope['path'] in self.PATHS
        ):
            query = scope['query_string'].decode('latin-1')
            target = f"{scope['path']}/{('?' + query) if query else ''}"
            await RedirectResponse(target, status_code=308)(scope, receive, send)
            return

        await self.app(scope, receive, send)
