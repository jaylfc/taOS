"""Send an app page's root-relative requests back to that app.

A Store app is served at /apps/<id>/ but written for the root of its own
origin. The proxy rewrites the URLs it can see (see
routes.service_proxy_rewrite); a URL the app's JavaScript builds at run time
(``fetch("/api/data")``, a lazily loaded ``/static/chunk.js``) still arrives
at the controller root. The browser names the page that asked in Referer
(the proxy sets ``Referrer-Policy: same-origin`` on app pages), so a request
from an /apps/<id>/ page to a path outside /apps/ is redirected (307, method
and body kept) to /apps/<id><path>.

It is a redirect, never an in-place proxy: the next hop goes through the
signed-in /apps/ route, so paths that are open on the controller (/static/)
can never serve app content without a sign-in.

Not redirected: the sign-in pages (/auth/...), service-worker script fetches,
and requests whose Referer is another origin.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_APP_PAGE_RE = re.compile(r"^/apps/([A-Za-z0-9][A-Za-z0-9._-]*)/")
_NEVER = ("/apps/", "/auth/")


def _app_from_referer(headers: dict[bytes, bytes]) -> str | None:
    referer = headers.get(b"referer", b"").decode("latin-1")
    if not referer:
        return None
    parts = urlsplit(referer)
    own = {headers.get(b"host", b"").decode("latin-1").lower()}
    forwarded = headers.get(b"x-forwarded-host", b"").decode("latin-1")
    if forwarded:
        own.add(forwarded.split(",", 1)[0].strip().lower())
    if not parts.netloc or parts.netloc.lower() not in own:
        return None
    match = _APP_PAGE_RE.match(parts.path)
    return match.group(1) if match else None


class AppRefererRouteMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if path == "/apps" or path.startswith(_NEVER):
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        if b"service-worker" in headers:
            return await self.app(scope, receive, send)
        app_id = _app_from_referer(headers)
        if app_id is None:
            return await self.app(scope, receive, send)
        target = f"/apps/{app_id}{(scope.get('raw_path') or path.encode()).decode('latin-1')}"
        query = scope.get("query_string", b"").decode("latin-1")
        if query:
            target = f"{target}?{query}"
        await send({
            "type": "http.response.start",
            "status": 307,
            "headers": [(b"location", target.encode("latin-1")), (b"content-length", b"0"),
                        (b"cache-control", b"no-store")],
        })
        await send({"type": "http.response.body", "body": b""})
