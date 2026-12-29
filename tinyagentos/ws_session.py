"""Sign-in of taOS's own browser sockets by the session cookie."""
from __future__ import annotations

from fastapi import WebSocket

from tinyagentos.origin_check import same_origin_request


def opened_by_other_page(websocket: WebSocket) -> bool:
    """True when a page that is not this controller's opened the socket.

    A page on another port of this host is same-site, so the browser attaches
    our cookies for it. Every browser names the page in Origin on a handshake,
    so one with neither Origin nor Sec-Fetch-Site comes from a program (native
    desktop, phone, bridge) and only needs its cookie.
    """
    named = any(h in websocket.headers for h in ("origin", "sec-fetch-site"))
    return named and not same_origin_request(websocket)


def ws_session_user(websocket: WebSocket) -> str | None:
    """The signed-in user of this handshake, or None to refuse it.

    No HTTP middleware sees a handshake, so the session is checked here, bound
    to the User-Agent as for HTTP.
    """
    if opened_by_other_page(websocket):
        return None
    token = websocket.cookies.get("taos_session", "")
    if not token:
        return None
    return websocket.app.state.auth.validate_session(
        token, user_agent=websocket.headers.get("user-agent", "")
    )
