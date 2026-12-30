"""Which computer a notification of ``POST /api/notifications/os`` comes from.

Two origins are taken, nothing else:

* this machine itself: a loopback connection without a forwarding header;
* a paired computer: the request carries the very session this controller gave
  that worker computer for this person (``sso_sessions``). Taking the pairing or the
  person's opt-in away ends that session, and with it this right.

An ordinary sign-in from another address stays refused: a web page or a copied
browser session cannot fill a person's list.
"""
from __future__ import annotations

import ipaddress

from fastapi import Request

#: A row raised longer ago than this was seen on the screen of the computer it
#: comes from: it goes into the list as read and no other screen announces it.
QUIET_AFTER_SECS = 3600


def _from_this_machine(request: Request) -> bool:
    if request.client is None or "x-forwarded-for" in request.headers or "forwarded" in request.headers:
        return False
    try:
        return ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


async def os_notification_origin(request: Request, user_id: str) -> tuple[bool, str]:
    """``(allowed, name of the paired computer or "")`` for a signed-in person."""
    sso = getattr(request.app.state, "sso", None)
    token = request.cookies.get("taos_session")
    # "session" is set only where the cookie itself was checked: with a bearer
    # token the cookie says nothing about who is asking.
    if token and getattr(request.state, "via", "") == "session" and getattr(sso, "_db", None) is not None:
        parts = (await sso.node_of_live_token(token=token, user_id=user_id) or "").split(":")
        if len(parts) == 3 and parts[0] == "worker":
            return True, parts[1]
    return _from_this_machine(request), ""
