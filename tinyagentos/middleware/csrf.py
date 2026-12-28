"""CSRF protection — double-submit cookie pattern.

How it works
------------
1. ``CSRFMiddleware`` sets a ``csrf_token`` cookie (non-HttpOnly, so JS can
   read it).  With a ``taos_session`` the token is bound to that session
   (``mint_csrf_token``) and is re-issued whenever the cookie does not verify
   for it, including on login.  Before a session exists (sign-in page) it is
   a plain random token, set only when the request carries none.
2. ``verify_csrf`` is a FastAPI dependency.  State-mutating routes
   (POST / PUT / PATCH / DELETE) that rely on session-cookie auth include
   this dependency.  It checks that the ``X-CSRF-Token`` request header
   matches the ``csrf_token`` cookie value AND that the cookie was minted
   for the request's ``taos_session`` (``verify_bound``), so a cookie planted
   from a sibling subdomain cannot satisfy it.
3. Routes authenticated exclusively via ``Authorization: Bearer <token>``
   do *not* need CSRF protection — the bearer token itself is unforgeable
   from a third-party origin.  Those routes skip ``verify_csrf``.

Bearer-exempt logic
-------------------
If the request carries a valid ``Authorization: Bearer …`` header the
dependency returns immediately without checking the CSRF header.  This
keeps the API / script / CLI flow unaffected.

Scope
-----
Only ``/auth/*`` mutating endpoints and any other session-authenticated
write paths should use ``Depends(verify_csrf)``.  Read-only GETs and
Bearer-gated routes are left untouched.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import HTTPConnection
from starlette.responses import Response

_COOKIE_NAME = "csrf_token"
_HEADER_NAME = "x-csrf-token"
_TOKEN_BYTES = 32  # 256 bits
_NONCE_BYTES = 16  # 128 bits; a bound token is "<nonce hex>.<hmac hex>"
_HEX_DIGITS = frozenset("0123456789abcdef")

# Routes that ESTABLISH a credential rather than act on one.
#
# These are exempt by PATH, deliberately and permanently.  They used to be
# exempt only as a side effect of the "no taos_session cookie" rule below,
# which is a proxy for "not signed in" — and that proxy inverts at exactly the
# wrong moment.  A browser holding an EXPIRED session cookie still SENDS it, so
# the rule concluded "this request is cookie-authenticated, enforce CSRF" about
# a user who was not authenticated at all and was trying to fix that.  The
# server-rendered sign-in form cannot satisfy a double-submit check either: it
# is a plain HTML form POST with no JavaScript to attach an X-CSRF-Token
# header.  The result was a 403 on every sign-in surface, i.e. a lockout that
# retrying cannot clear — terminal on a keyboard-less kiosk (#2081).
#
# Exempting them costs nothing that was ever being protected: there is no
# session to hijack until one of these routes mints it.  Login CSRF (forcing a
# victim to sign in as the attacker) remains possible, as it already was for
# every cookie-less caller, which is the overwhelmingly common case.  Closing
# that would need a signed hidden form field, not this dependency.
#
# Keep this list MINIMAL.  Anything that acts on an already-valid session must
# stay protected; `tests/test_csrf_login_lockout.py` holds that direction.
_CREDENTIAL_PATHS = frozenset(
    {
        "/auth/login",       # password form + SPA handoff
        "/auth/console-ticket",  # the shell launcher's one-time ticket
        "/auth/pin-login",   # console PIN keypad
        "/auth/swipe-unlock",  # console swipe (single-user, method "swipe")
        "/auth/setup",       # first-run account creation
        "/auth/complete",    # invited user setting their password
        "/setup/complete",   # first-boot wizard (dashboard router, form POST)
    }
)

# Every entry above is also in ``auth_middleware.EXEMPT_PATHS`` -- that is the
# authoritative list of paths reachable with no credential, and a path can only
# need this exemption if it is on it.  ``test_csrf_login_lockout.py`` asserts
# the containment so the two lists cannot drift apart.


def _bound_mac(secret: bytes, session_id: str, nonce: str) -> str:
    return hmac.new(
        secret, (session_id + nonce).encode("utf-8", "surrogatepass"), hashlib.sha256
    ).hexdigest()


def mint_csrf_token(secret: bytes, session_id: str) -> str:
    """Mint a CSRF token bound to ``session_id``.

    Shape: ``<nonce>.<hmac_sha256(secret, session_id + nonce)>``, both hex.
    Only the holder of ``secret`` can mint a token that ``verify_bound``
    accepts for a given session, so a cookie planted from a sibling subdomain
    (``Domain=.taos.my``) no longer satisfies the double-submit check.
    """
    if not isinstance(secret, bytes) or not secret:
        raise ValueError("secret must be non-empty bytes")
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("session_id must be a non-empty string")
    nonce = secrets.token_hex(_NONCE_BYTES)
    return f"{nonce}.{_bound_mac(secret, session_id, nonce)}"


def verify_bound(secret: bytes, token: object, session_id: object) -> bool:
    """Return True only if ``token`` was minted for ``session_id`` under ``secret``.

    Never raises: any malformed input (wrong type, wrong shape, non-hex,
    empty secret or session) is simply ``False``.  The MAC comparison is
    constant-time via ``hmac.compare_digest``.
    """
    if not isinstance(secret, bytes) or not secret:
        return False
    if not isinstance(session_id, str) or not session_id:
        return False
    if not isinstance(token, str):
        return False
    nonce, sep, mac = token.partition(".")
    if (
        not sep
        or len(nonce) != _NONCE_BYTES * 2
        or len(mac) != hashlib.sha256().digest_size * 2
        or not _HEX_DIGITS.issuperset(nonce)
        or not _HEX_DIGITS.issuperset(mac)
    ):
        return False
    return hmac.compare_digest(mac, _bound_mac(secret, session_id, nonce))


_SECRET_CONTEXT = b"taos-csrf-binding-v1"


def get_csrf_secret(app) -> bytes:
    """Return the key that binds CSRF tokens to sessions, cached on ``app.state``.

    Derived from the persistent local auth token (``<data_dir>/.auth_local_token``)
    so issued tokens survive a restart without a new secret file.  The HMAC
    with a fixed context string means the CSRF key is not the local token
    itself.  An app without an auth manager (a bare test app) gets a
    per-process random key instead.
    """
    secret = getattr(app.state, "csrf_secret", None)
    if secret:
        return secret
    secret = csrf_secret_for_auth(getattr(app.state, "auth", None))
    if secret is None:
        secret = secrets.token_bytes(32)
    app.state.csrf_secret = secret
    return secret


def csrf_secret_for_auth(auth_mgr) -> bytes | None:
    """The binding key derived from ``auth_mgr``'s local token, or None."""
    if auth_mgr is None:
        return None
    try:
        local_token = auth_mgr.get_local_token()
    except Exception:
        return None
    if not local_token:
        return None
    return hmac.new(
        local_token.encode("utf-8"), _SECRET_CONTEXT, hashlib.sha256
    ).digest()


def _issued_session(response: Response) -> str | None:
    """The ``taos_session`` value this response sets, ``""`` if it deletes it,
    ``None`` if it does not touch it."""
    issued = None
    for line in response.headers.getlist("set-cookie"):
        name, _, rest = line.split(";", 1)[0].partition("=")
        if name.strip() == "taos_session":
            issued = rest.strip().strip('"')
    return issued


class CSRFMiddleware(BaseHTTPMiddleware):
    """Ensure every response carries a ``csrf_token`` cookie.

    The cookie is:
    * ``SameSite=Strict`` — blocks cross-site requests at the browser level
      (defence in depth; the double-submit check is the hard enforcement).
    * NOT ``HttpOnly`` — JavaScript must be able to read it so the SPA can
      include it in ``X-CSRF-Token`` headers for API calls.
    * ``Path=/`` — available site-wide.
    * No ``max_age`` — session cookie; expires on browser close.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        existing = request.cookies.get(_COOKIE_NAME)
        session_token = request.cookies.get("taos_session")
        response = await call_next(request)
        issued_session = _issued_session(response)
        if issued_session:
            # Login / session creation: bind to the session just minted.
            bind_to = issued_session
        elif issued_session is None and not getattr(
            request.state, "clear_stale_session", False
        ):
            bind_to = session_token
        else:
            bind_to = None
        token = None
        replace_host_cookie = False
        if bind_to:
            # Re-issue whenever the cookie does not verify for this session:
            # a pre-login unbound token, a pre-change cookie, or one planted
            # from a sibling subdomain.
            secret = get_csrf_secret(request.app)
            if issued_session or not verify_bound(secret, existing, bind_to):
                token = mint_csrf_token(secret, bind_to)
                replace_host_cookie = True
        elif not existing:
            # No session yet (sign-in page): today's unbound token.
            token = secrets.token_hex(_TOKEN_BYTES)
        if replace_host_cookie:
            # Delete before setting: a replaced cookie keeps its creation time,
            # so a newer parent-Domain csrf_token planted from a sibling
            # subdomain would stay last in the Cookie header (the value read
            # here) and every retry would 403. A fresh cookie sorts last.
            response.delete_cookie(_COOKIE_NAME, samesite="strict", path="/")
        if token:
            response.set_cookie(
                _COOKIE_NAME,
                token,
                httponly=False,
                samesite="strict",
                path="/",
            )
        if getattr(request.state, "clear_stale_session", False):
            already_set = any(
                line.split(";")[0].strip().split("=", 1)[0].strip() == "taos_session"
                for line in response.headers.getlist("set-cookie")
            )
            if not already_set:
                response.delete_cookie(
                    "taos_session",
                    httponly=True,
                    samesite="strict",
                    path="/",
                )
        return response


def session_csrf_ok(conn: HTTPConnection, session_token: str) -> bool:
    """The double-submit + session-binding check, for an exempt path's own use.

    A credential path is exempt from ``verify_csrf`` by path, so a branch in
    one that acts on the caller's already-valid session (``/auth/complete``
    completing an invite from the pending session) must check this itself.
    """
    cookie_token = conn.cookies.get(_COOKIE_NAME, "")
    header_token = conn.headers.get(_HEADER_NAME, "")
    if not cookie_token or not header_token or not session_token:
        return False
    if not secrets.compare_digest(cookie_token, header_token):
        return False
    return verify_bound(get_csrf_secret(conn.app), cookie_token, session_token)


def verify_csrf(conn: HTTPConnection) -> None:
    """FastAPI dependency — enforce the double-submit CSRF check.

    Typed as ``HTTPConnection`` (the shared base of ``Request`` and
    ``WebSocket``) so FastAPI injects it on BOTH http and websocket scopes.
    A plain ``Request`` param would make FastAPI call the dependency with no
    argument on a websocket route (TypeError), and ``Request | None`` is not a
    valid injectable type at all — either one breaks route registration when
    this dependency is attached at the router level (``dependencies=_csrf``)
    and that router also carries an ``@router.websocket`` route.

    Scope
    -----
    * WebSocket routes are exempt: a websocket connection has no HTTP method
      and is not susceptible to form-based CSRF (its handshake is
      authenticated in-handler via the session cookie), so skip.
    * Safe HTTP methods (GET / HEAD / OPTIONS) are always exempt.
    * Requests authenticated via ``Authorization: Bearer …`` are exempt —
      the bearer token itself is unforgeable from a third-party origin.
    * Credential-establishing routes (``_CREDENTIAL_PATHS``) are exempt by
      path.  They must work for a browser that is holding a STALE session
      cookie, which is precisely when the cookie rule below stops exempting
      them.
    * Requests without a ``taos_session`` cookie are exempt — without an
      active cookie-session there is nothing for CSRF to hijack.

    For protected requests the ``X-CSRF-Token`` header must match the
    ``csrf_token`` cookie value (double-submit pattern), and the cookie must
    verify as bound to the request's ``taos_session``.
    """
    # WebSocket scope has no HTTP method — not CSRF-able; skip.
    method = getattr(conn, "method", None)
    if method is None or method in ("GET", "HEAD", "OPTIONS", "TRACE"):
        return

    # Bearer-authenticated requests are not subject to CSRF.
    auth_header = conn.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return

    # A session cookie that is present but stale is the same as no session for
    # CSRF purposes: there is no live session to hijack.  Signal the response
    # middleware to drop it so the browser stops sending it on the next request.
    session_token = conn.cookies.get("taos_session")
    if session_token:
        try:
            auth_mgr = conn.app.state.auth
        except (KeyError, AttributeError):
            auth_mgr = None
        # Reuse the AuthMiddleware's cookie-only session validation memo (round 3,
        # tsk-ykecy4 defect 1). This is NOT the generic ``conn.state.user_id``:
        # bearer/local-token auth also sets user_id, and reusing that here would
        # treat a bearer-authenticated request as a validated cookie session (the
        # conflation this replaces). Only ``session_validated`` -- stamped exactly
        # when AuthMiddleware validated a ``taos_session`` cookie -- is reused.
        if not getattr(conn.state, "session_validated", False):
            if auth_mgr is not None and auth_mgr.validate_session(
                session_token, conn.headers.get("user-agent")
            ) is None:
                conn.state.clear_stale_session = True
                return

    # Signing in must work while a stale cookie is present. Checked AFTER the
    # session-validation block above so that a stale cookie is cleared there,
    # but kept here so a VALID cookie on these paths is still exempt (they
    # establish a credential, so CSRF does not apply).
    if conn.url.path.rstrip("/") in _CREDENTIAL_PATHS:
        return

    # No session cookie → not cookie-authenticated → no CSRF risk.
    if not session_token:
        return

    cookie_token = conn.cookies.get(_COOKIE_NAME, "")
    header_token = conn.headers.get(_HEADER_NAME, "")

    if not cookie_token or not header_token:
        raise HTTPException(status_code=403, detail="CSRF token missing")

    if not secrets.compare_digest(cookie_token, header_token):
        raise HTTPException(status_code=403, detail="CSRF token mismatch")

    # The cookie must also have been minted for THIS session.  A pre-change
    # unbound cookie, or one planted from a sibling subdomain, fails here;
    # CSRFMiddleware re-issues a bound cookie on this same 403 response, so a
    # caller that re-reads the cookie and retries once goes through.
    if not verify_bound(get_csrf_secret(conn.app), cookie_token, session_token):
        raise HTTPException(status_code=403, detail="CSRF token not bound to session")
