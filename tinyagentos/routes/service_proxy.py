"""Reverse-proxy routes for installed services.

Every installed service gets a stable URL:
    /apps/{app_id}/         → proxied to http://{runtime_host}:{runtime_port}/

The controller looks up the current runtime location from InstalledAppsStore.
When a service migrates between hosts, update_runtime_location() is called and
the URL keeps working transparently.

Apps are written for the root of their own origin, so responses are kept
inside the prefix (see service_proxy_rewrite) and WebSockets pass through with
the same sign-in (see service_proxy_ws). The header-token CSRF check does not
fit an app's own forms, so unsafe methods must come from this origin instead.
"""
from __future__ import annotations

import logging

import codecs

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from tinyagentos.issued_cookies import TAOS_ISSUED_COOKIES
from tinyagentos.origin_check import desktop_origin_ok
from tinyagentos.proxy_http_client import new_proxy_client
from tinyagentos.routes.service_proxy_rewrite import (
    APP_REFERRER_POLICY,
    MAX_REWRITE_BYTES,
    REWRITE_TYPES,
    app_prefix,
    rewrite_body,
    rewrite_location,
    rewrite_set_cookie,
)

logger = logging.getLogger(__name__)

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def verify_same_origin(request: Request) -> None:
    """Refuse a state-changing request a browser sent from another origin.

    Stands in for the double-submit CSRF token on this router: an app's own
    form or fetch cannot carry taOS's X-CSRF-Token header, but the browser
    always names the origin of a POST. A missing Origin and Sec-Fetch-Site
    means no browser sent it (an agent or script with its own credential).
    """
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get("origin") is not None:
        if not desktop_origin_ok(request):
            raise HTTPException(status_code=403, detail="cross-origin request refused")
        return
    site = request.headers.get("sec-fetch-site")
    if site and site not in ("same-origin", "none"):
        raise HTTPException(status_code=403, detail="cross-origin request refused")


router = APIRouter()

# Hop-by-hop headers must not be forwarded between proxy and upstream/client.
# RFC 2616 §13.5.1 + Proxy-Authorization added per security best practice.
_HOP_BY_HOP = frozenset({
    "connection",
    "keep-alive",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
})

# Controller-scoped credentials must never leak to the upstream service
# container. Every cookie this origin issues is stripped out of Cookie;
# everything else in the cookie header passes through unchanged. The shared set
# is imported rather than restated -- four local copies is exactly how
# csrf_token, taos_browser and taos_cs came to leak from all four proxies.
_SENSITIVE_HEADERS = frozenset({"authorization"})
_STRIPPED_COOKIES = TAOS_ISSUED_COOKIES


def _new_http_client() -> httpx.AsyncClient:
    """The shared upstream client; it never keeps a cookie (see proxy_http_client)."""
    return new_proxy_client(timeout=60.0)


# Module-level HTTP client for proxying — avoids per-request connection churn
# and allows send(stream=True) with BackgroundTask cleanup.
_http_client = _new_http_client()


def _strip_taos_cookies(cookie_header: str) -> str:
    """Remove controller-owned cookies from a Cookie header, keep the rest."""
    if not cookie_header:
        return ""
    from http.cookies import SimpleCookie
    jar = SimpleCookie()
    try:
        jar.load(cookie_header)
    except Exception:
        return cookie_header
    for name in _STRIPPED_COOKIES:
        jar.pop(name, None)
    return "; ".join(f"{k}={m.value}" for k, m in jar.items())


def _filter_headers(headers: dict) -> dict:
    filtered: dict[str, str] = {}
    for k, v in headers.items():
        kl = k.lower()
        if kl in _HOP_BY_HOP or kl in _SENSITIVE_HEADERS:
            continue
        if kl == "cookie":
            stripped = _strip_taos_cookies(v)
            if not stripped:
                continue
            filtered[k] = stripped
            continue
        filtered[k] = v
    return filtered


@router.get("/apps/{app_id}", include_in_schema=False)
async def redirect_no_slash(app_id: str):
    """Redirect /apps/{app_id} → /apps/{app_id}/ so relative links work."""
    return RedirectResponse(url=f"/apps/{app_id}/", status_code=307)


def app_basic_auth(headers) -> str | None:
    """The browser's HTTP Basic credentials for the app, if it sent any.

    taOS's own credentials are Bearer tokens and are never forwarded; Basic
    is only ever the app's own sign-in (NZBGet and others use it).
    """
    value = headers.get("authorization", "")
    return value if value[:6].lower() == "basic " else None


def _accept_encoding(client_value: str) -> str:
    """Only encodings the proxy can decode when it has to rewrite a body."""
    wanted = [t.split(";")[0].strip().lower() for t in client_value.split(",")]
    usable = [t for t in ("gzip", "deflate") if t in wanted]
    return ", ".join(usable) or "identity"


def _upstream_headers(request: Request, prefix: str, upstream_base: str, ui_path: str) -> dict:
    headers = _filter_headers(dict(request.headers))
    for key in [k for k in headers if k.lower() in ("origin", "referer", "accept-encoding")]:
        del headers[key]
    headers["accept-encoding"] = _accept_encoding(request.headers.get("accept-encoding", ""))
    basic = app_basic_auth(request.headers)
    if basic:
        headers["authorization"] = basic
    # Tell the app where it is mounted; apps that honour this build correct URLs.
    headers["x-forwarded-prefix"] = prefix
    headers["x-script-name"] = prefix
    # The browser's origin was checked above; the app sees a request from
    # itself, so its own cross-site checks (Django, qBittorrent ...) pass.
    if request.headers.get("origin") is not None:
        headers["origin"] = upstream_base
    referer = request.headers.get("referer", "")
    marker = referer.find(prefix + "/")
    if marker != -1 and _is_own_origin(request, referer[:marker]):
        headers["referer"] = upstream_base + ui_path + referer[marker + len(prefix):]
    return headers


def _is_own_origin(request: Request, origin: str) -> bool:
    """True when *origin* (``scheme://host[:port]``) is the host the browser addressed."""
    host = request.headers.get("host", "")
    return bool(host) and "://" in origin and origin.split("://", 1)[1].lower() == host.lower()


def _response_headers(upstream_resp, prefix: str, upstream_base: str, ui_path: str,
                      rewritten: bool) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    has_csp = False
    for key, value in upstream_resp.headers.multi_items():
        kl = key.lower()
        if kl in _HOP_BY_HOP or kl in _SENSITIVE_HEADERS or kl == "referrer-policy":
            continue
        if rewritten and kl in ("content-length", "content-encoding"):
            continue
        if kl == "set-cookie":
            value = rewrite_set_cookie(value, prefix)
            if value is None:
                continue
        elif kl == "location":
            value = rewrite_location(value, upstream_base, ui_path, prefix)
        elif kl == "content-security-policy":
            has_csp = True
        out.append((kl, value))
    out.append(("referrer-policy", APP_REFERRER_POLICY))
    if not has_csp:
        # The desktop's own CSP (script-src 'self') would block the app's
        # inline scripts; an app without a policy only keeps framing limited.
        out.append(("content-security-policy", "frame-ancestors 'self'"))
    return out


def _rewrite_charset(upstream_resp) -> str | None:
    """The body's charset when it is a page or stylesheet worth rewriting."""
    content_type = upstream_resp.headers.get("content-type", "").lower()
    if not content_type.startswith(REWRITE_TYPES):
        return None
    if upstream_resp.headers.get("content-disposition", "").lower().startswith("attachment"):
        return None  # a file being downloaded is handed over byte for byte
    length = upstream_resp.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_REWRITE_BYTES:
        return None
    charset = "utf-8"
    for param in content_type.split(";")[1:]:
        name, _, val = param.strip().partition("=")
        if name == "charset" and val:
            charset = val.strip('"')
    try:
        codecs.lookup(charset)
    except LookupError:
        return None
    return charset


async def _rewritten_response(upstream_resp, charset: str, prefix: str):
    content_type = upstream_resp.headers.get("content-type", "").lower()
    chunks, size = [], 0
    stream = upstream_resp.aiter_bytes()
    async for chunk in stream:
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_REWRITE_BYTES:
            # Too big to hold: send what we have and the rest unchanged.
            async def _rest():
                for c in chunks:
                    yield c
                async for c in stream:
                    yield c
            return StreamingResponse(_rest(), status_code=upstream_resp.status_code,
                                     background=BackgroundTask(upstream_resp.aclose))
    await upstream_resp.aclose()
    body = rewrite_body(b"".join(chunks), content_type, charset, prefix)
    return Response(body, status_code=upstream_resp.status_code)


@router.api_route(
    "/apps/{app_id}/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"],
    include_in_schema=False,
    dependencies=[Depends(verify_same_origin)],
)
async def service_proxy(app_id: str, path: str, request: Request):
    installed_apps = getattr(request.app.state, "installed_apps", None)
    if installed_apps is None:
        return _json_error("Service registry unavailable", 503)

    loc = await installed_apps.get_runtime_location(app_id)
    if loc is None:
        # Check if installed at all to give a better error message.
        is_installed = await installed_apps.is_installed(app_id)
        if not is_installed:
            return _json_error(f"App '{app_id}' is not installed", 404)
        return _json_error(
            f"App '{app_id}' has no runtime location recorded. "
            "Re-install or migrate the service to register a host:port.",
            503,
        )

    ui_path = (loc.get("ui_path") or "/").rstrip("/")
    upstream_path = ui_path + "/" + path if path else ui_path + "/"
    upstream_base = f"http://{loc['runtime_host']}:{loc['runtime_port']}"
    upstream = f"{upstream_base}{upstream_path}"
    query = request.url.query
    if query:
        upstream = f"{upstream}?{query}"
    prefix = app_prefix(app_id)

    async def _stream_body():
        async for chunk in request.stream():
            yield chunk

    # Only a request that has a body is sent with one: a bodiless GET sent
    # chunked leaves a stray terminator on the kept-alive connection.
    has_body = "content-length" in request.headers or "transfer-encoding" in request.headers
    try:
        req = _http_client.build_request(
            method=request.method,
            url=upstream,
            headers=_upstream_headers(request, prefix, upstream_base, ui_path),
            content=_stream_body() if has_body else None,
        )
        upstream_resp = await _http_client.send(req, stream=True, follow_redirects=False)
    except httpx.ConnectError:
        return _json_error(
            f"Cannot reach {app_id} at {loc['runtime_host']}:{loc['runtime_port']}. "
            "The service may be stopped or still starting.",
            502,
        )
    except httpx.TimeoutException:
        return _json_error(f"Upstream {app_id} timed out", 504)

    charset = _rewrite_charset(upstream_resp) if request.method != "HEAD" else None
    headers = _response_headers(upstream_resp, prefix, upstream_base, ui_path,
                                rewritten=charset is not None)
    if charset is not None:
        response = await _rewritten_response(upstream_resp, charset, prefix)
    else:
        # Raw bytes: the body stays in the Content-Encoding its headers name.
        response = StreamingResponse(
            upstream_resp.aiter_raw(),
            status_code=upstream_resp.status_code,
            background=BackgroundTask(upstream_resp.aclose),
        )
    for key, value in headers:
        response.raw_headers.append((key.encode("latin-1"), value.encode("latin-1")))
    return response


# WebSocket passthrough (same sign-in): see service_proxy_ws.
from tinyagentos.routes.service_proxy_ws import router as _ws_router  # noqa: E402

router.include_router(_ws_router)


def _json_error(message: str, status_code: int):
    from fastapi.responses import JSONResponse
    return JSONResponse({"error": message}, status_code=status_code)
