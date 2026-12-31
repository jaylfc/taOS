"""The cookies of the account service (taos.my) on this controller's address.

Its session cookie has the same name as our own, so each of its cookies is kept
here as ``taosmy_<name>``, and only those go back to it, without the prefix.
"""
from __future__ import annotations

from tinyagentos.issued_cookies import UPSTREAM_ACCOUNT_COOKIE_PREFIX


def rewrite_set_cookie(value: str, secure_ok: bool) -> str | None:
    """Namespace and rescope an upstream Set-Cookie for this proxy origin.

    The cookie name is prefixed with ``taosmy_`` and the value is
    preserved byte-for-byte. The Domain attribute is dropped (the cookie was
    issued for taos.my but the browser is talking to this host), and Secure is
    dropped when the proxy connection is not HTTPS, since a Secure cookie is
    rejected over plain HTTP. A deletion (Max-Age=0 / past Expires) keeps its
    attributes, so it deletes the prefixed cookie.

    Returns ``None`` for a Set-Cookie with no ``=`` or an empty name: it is
    dropped rather than relayed under some guessed name.
    """
    parts = value.split(";")
    name, eq, val = parts[0].partition("=")
    name = name.strip()
    if not eq or not name:
        return None
    kept: list[str] = [f"{UPSTREAM_ACCOUNT_COOKIE_PREFIX}{name}={val.strip()}"]
    for part in parts[1:]:
        p = part.strip()
        low = p.lower()
        if low.startswith("domain="):
            continue
        if low == "secure" and not secure_ok:
            continue
        kept.append(p)
    return "; ".join(kept)


def upstream_cookie_header(cookie_header: str) -> str | None:
    """Build the Cookie header to send to taos.my from the browser's header.

    ALLOW-list: only cookies named ``taosmy_<name>`` are forwarded, as
    ``<name>=<value>``. Anything else is never forwarded. A bare
    ``taosmy_`` (empty remainder) or a cookie with no ``=`` is dropped. Returns
    ``None`` when nothing remains so no Cookie header is sent at all.
    """
    kept: list[str] = []
    for part in cookie_header.split(";"):
        name, eq, val = part.strip().partition("=")
        name = name.strip()
        if not eq or not name.startswith(UPSTREAM_ACCOUNT_COOKIE_PREFIX):
            continue
        bare = name[len(UPSTREAM_ACCOUNT_COOKIE_PREFIX):]
        if not bare:
            continue
        kept.append(f"{bare}={val.strip()}")
    return "; ".join(kept) or None
