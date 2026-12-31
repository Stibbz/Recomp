from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from fastapi.responses import HTMLResponse

from .config import get_settings
from .security import CONTENT_SECURITY_POLICY, SecurityMiddleware
from .routers import daily, goals, ingest, me, metrics, progress


PLACEHOLDER_HTML = """<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Recomp</title>
<style>
  :root { color-scheme: light dark; }
  body { font: 16px/1.6 -apple-system, BlinkMacSystemFont, system-ui, sans-serif;
         max-width: 34rem; margin: 12vh auto; padding: 0 1.5rem; }
  h1 { font-size: 1.35rem; margin: 0 0 .3rem; }
  p { color: #6b7280; }
  code { background: rgba(128,128,128,.16); padding: .1em .4em; border-radius: 3px; }
  #who { font-weight: 600; color: #1f8577; }
  ul { padding-left: 1.1rem; }
</style>
<h1>Recomp</h1>
<p>The backend is up. The interface arrives in a later phase.</p>
<p>Signed in as <span id="who">checking&hellip;</span></p>
<ul>
  <li><a href="/api/me">/api/me</a> &mdash; your identity as the server sees it</li>
  <li><a href="/api/me/ingest-status">/api/me/ingest-status</a> &mdash; last successful push</li>
</ul>
<script>
  fetch("/api/me", { credentials: "include" })
    .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
    .then(function (u) { document.getElementById("who").textContent = u.authentik_username; })
    .catch(function (e) { document.getElementById("who").textContent = "not identified (" + e + ")"; });
</script>
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    # Fail loudly at startup rather than serving unidentified requests (§9).
    settings.validate_auth_posture()
    os.makedirs(settings.photo_root, exist_ok=True)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    # The API browser is a development tool. It loads its scripts from a CDN, and
    # behind the SSO wall it would be a page that can call every write endpoint.
    docs = not settings.trust_auth_headers
    app = FastAPI(
        title="Body Recomposition Tracker",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.add_middleware(SecurityMiddleware)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """No auth, no data -- this is the container healthcheck."""
        return {"status": "ok"}

    app.include_router(ingest.router)
    app.include_router(me.router)
    app.include_router(daily.router)
    app.include_router(goals.router)
    app.include_router(metrics.router)
    app.include_router(progress.router)

    # Further routers land here as later phases arrive; the SPA catch-all must
    # stay last so it never shadows /api.
    static_root = Path(settings.static_root)
    if static_root.is_dir():
        app.mount("/", StaticFiles(directory=static_root, html=True), name="static")
    else:
        # No frontend build yet (Phase 6). Without this, "/" is a bare JSON 404,
        # which looks like a broken deployment rather than an unfinished one.
        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        async def placeholder() -> HTMLResponse:
            # The one page with an inline script and style of its own.
            return HTMLResponse(
                PLACEHOLDER_HTML,
                headers={
                    "Content-Security-Policy": CONTENT_SECURITY_POLICY
                    + "; script-src 'unsafe-inline'; style-src 'unsafe-inline'"
                },
            )

    return app


app = create_app()
