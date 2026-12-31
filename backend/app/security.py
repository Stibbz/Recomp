"""Response headers, and the cross-site write check.

Written as plain ASGI rather than BaseHTTPMiddleware so that file responses are
streamed through untouched.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

#: Everything the app needs is served by the app. `blob:` is the photo being
#: previewed before it is uploaded.
CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "img-src 'self' blob: data:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)

SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: Authenticated by a bearer token, which a browser never attaches by itself, so
#: there is nothing for another site to ride on.
TOKEN_PATHS = frozenset({"/api/ingest"})


def is_cross_site(headers: Headers) -> bool:
    """Whether a browser says this request came from another site.

    The SSO cookie is attached by the browser whoever wrote the page, so without
    this a form on any website could post into the app as whoever is signed in.
    `same-site` is refused too: the other services on the domain are not this
    app. A request with neither header is not from a browser.
    """
    fetch_site = headers.get("sec-fetch-site")
    if fetch_site is not None:
        return fetch_site not in ("same-origin", "none")
    origin = headers.get("origin")
    if origin is None:
        return False
    return urlsplit(origin).netloc != headers.get("host")


def _cache_control(path: str) -> str:
    if path.startswith("/api/"):
        # Health data has no business in a disk cache. Photos set their own.
        return "no-store"
    if path.startswith("/assets/"):
        # Vite puts a content hash in the name, so a changed file is a new URL.
        return "public, max-age=31536000, immutable"
    # The shell names the hashed assets; a stale one asks for files that the last
    # deploy removed.
    return "no-cache"


class SecurityMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if message["status"] < 400:
                    headers.setdefault("Cache-Control", _cache_control(path))
                else:
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        if (
            scope["method"] not in SAFE_METHODS
            and path not in TOKEN_PATHS
            and is_cross_site(Headers(scope=scope))
        ):
            response = JSONResponse({"detail": "cross-site request"}, status_code=403)
            await response(scope, receive, send_with_headers)
            return

        await self.app(scope, receive, send_with_headers)
