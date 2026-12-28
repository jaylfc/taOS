# tinyagentos/a2a_bus_access.py
"""Credential and URL helpers shared by the A2A bus proxy and its callers.

These helpers were extracted from ``tinyagentos/routes/a2a_bus.py`` unchanged
so that module stays within its file-size baseline while the bus read/write
proxies, the unified chat bus view, the device agent list and the GPU lease
routes all keep resolving the bus URL and the credential-crossing rule from
ONE place. ``routes/a2a_bus.py`` imports the names back, so every existing
importer (``device_agents``, ``a2a_gpu_lease``, ``decisions``,
``project_invites``, ``settings``, ``chat_unified_bus_view``) keeps working.

The crossing rule is the security boundary: a registry credential rides
``https://`` anywhere, or ``http://`` only on a loopback host, and is never
logged. See ``_credential_may_cross`` and ``_bus_read_headers``.
"""
from __future__ import annotations

import ipaddress
import logging
import os
from urllib.parse import urlparse

from fastapi import Request

logger = logging.getLogger(__name__)

#: Destinations the withheld-credential warning already named. One warning per
#: destination per process: a non-loopback http bus withholds on EVERY read, so
#: warning per read would flood the log with the same line.
_withheld_warned: set[str] = set()

_DEFAULT_BUS_URL = "http://127.0.0.1:7900"


def _bus_url() -> str:
    """Resolve the bus base URL from the environment, trailing slash stripped."""
    return os.environ.get("TAOS_A2A_BUS_URL", _DEFAULT_BUS_URL).rstrip("/")


def _is_url_safe_for_credential(url: str, *, allow_private: bool = False) -> bool:
    """Return True when *url* is safe to carry a credential.

    Safe = https anywhere, or http on a loopback or (when *allow_private*
    is True) private / tailnet address. Public http endpoints must never
    carry a credential in cleartext.
    """
    parsed = urlparse(url)
    if parsed.scheme == "https":
        return True
    if parsed.scheme != "http":
        return False
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return False
    if hostname == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(hostname)
    except ValueError:
        # Not an IP address: could be a hostname. When allow_private=True,
        # trust bare hostnames that look like LAN / tailnet names:
        #   - ends with .local, .lan, .home.arpa, .ts.net
        #   - single-label (no dot at all)
        if allow_private:
            if hostname.endswith((".local", ".lan", ".home.arpa", ".ts.net")):
                return True
            if "." not in hostname:
                return True
        return False
    if addr.is_loopback:
        return True
    if allow_private:
        if addr.is_private:
            if addr.version == 6:
                # Exclude documentation range 2001:db8::/32 (RFC 3849) from
                # the generic is_private bucket: those addresses are not
                # routable on any real network and must not be advertised in
                # credential-bearing bundles.
                doc_net = ipaddress.ip_network("2001:db8::/32")
                if addr in doc_net:
                    return False
            return True
        # Tailscale CGNAT range 100.64.0.0/10 is not flagged as private by
        # Python's ipaddress, but is a tailnet address and should be trusted.
        if addr.version == 4:
            tailscale_net = ipaddress.ip_network("100.64.0.0/10")
            if addr in tailscale_net:
                return True
        # Tailscale ULA fd7a:115c:a1e0::/48 is already is_private (ULA), but
        # keep the explicit check for clarity / future-proofing.
        if addr.version == 6:
            tailscale_ula = ipaddress.ip_network("fd7a:115c:a1e0::/48")
            if addr in tailscale_ula:
                return True
    return False


def _credential_may_cross(bus_url: str) -> bool:
    """Return True when the caller's registry credential may be forwarded to *bus_url*.

    The credential is forwarded over:

    - any ``https://`` destination (TLS protects it in transit), or
    - an ``http://`` destination whose host is a loopback address
      (``127.0.0.1``, ``::1``, or the literal hostname ``localhost``), because
      the traffic never leaves the host.

    Non-loopback ``http://`` destinations drop the credential: forwarding a
    long-lived registry JWT in cleartext across the LAN would hand a replayable
    credential to a passive observer.

    The operator can opt back in for a specific non-loopback deployment by
    setting ``TAOS_A2A_BUS_ALLOW_INSECURE_CREDENTIAL`` to any truthy value.

    The host check uses parsed address resolution, not substring matching:
    ``http://127.0.0.1.evil.test:7900`` does NOT count as loopback.
    """
    if _is_url_safe_for_credential(bus_url, allow_private=False):
        return True
    return bool(os.environ.get("TAOS_A2A_BUS_ALLOW_INSECURE_CREDENTIAL"))


def _controller_service_token(request: Request) -> str | None:
    """This controller's own service identity token, or None.

    Admin-session and host-local-token callers have no bus-verifiable credential
    of their own (a session cookie and the host local token are not registry
    JWTs), so the proxy presents the controller's SERVICE identity instead --
    never the user's session cookie, which the bus could not verify anyway.
    None means no service token is available (not minted, expired or
    unreadable): the read then goes on as today, without a credential.  The
    token is never logged.
    """
    from tinyagentos.agent_registry_store import verify_registry_token
    from tinyagentos.controller_service_identity import controller_token_path

    # Resolve app state from the scope, not request.app: a directly-constructed
    # Request (some tests call bus_stream with a bare scope) has no "app" key,
    # and request.app would raise KeyError there. A stub request that only
    # carries .app (device-state tests) has no scope, so fall back to .app.
    # No app state means no service token is available, so the read goes on
    # as today.
    scope = getattr(request, "scope", None)
    app = scope.get("app") if isinstance(scope, dict) else getattr(request, "app", None)
    state = getattr(app, "state", None)
    if state is None:
        return None
    data_dir = getattr(state, "data_dir", None)
    keypair = getattr(state, "agent_registry_keypair", None)
    if data_dir is None or keypair is None:
        return None
    try:
        raw = controller_token_path(data_dir).read_text(encoding="utf-8").strip()
        claims = verify_registry_token(raw, keypair[1])
    except (OSError, ValueError):
        return None
    sub = claims.get("sub")
    if not raw or not isinstance(sub, str) or not sub:
        return None
    return raw


def _bus_read_headers(credential: str | None) -> dict[str, str]:
    """Authorization header for the upstream bus READ, or {} when none travels.

    Same crossing rule as the send path (_credential_may_cross): the credential
    rides https:// anywhere, or http:// only on a loopback host; a non-loopback
    http destination withholds it (the read continues without a credential).
    httpx read clients are constructed with follow_redirects=False, so a token
    never rides a redirect to another host either.

    The withheld warning names the destination ONCE per process: every read to
    a non-loopback http bus withholds, and a per-read warning would flood the
    log with the same line.
    """
    if not credential:
        return {}
    bus = _bus_url()
    if not _credential_may_cross(bus):
        if bus not in _withheld_warned:
            _withheld_warned.add(bus)
            logger.warning(
                "A2A bus read credential withheld for non-loopback http destination %s",
                bus,
            )
        return {}
    return {"Authorization": f"Bearer {credential}"}


def _bearer_token(request: Request) -> str | None:
    """Return the caller's raw Bearer credential, or None when absent.

    Returned VERBATIM: it is forwarded to the bus, which verifies the signature
    over the exact bytes it was signed with. Normalising it here (trimming
    interior characters, re-encoding) would invalidate the signature and turn a
    verifiable send into a rejected one.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None
    return auth_header[7:].strip() or None
