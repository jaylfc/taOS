"""Pairing a small (embedded) device by QR code: the rules shared by the pair
routes, the owner's dialog routes and every place that answers a Decision.

A new ``embedded`` request shows a QR code on the owner's desktop. The device
scans it, and only then can the owner approve. The QR text carries the SHA-256
of the device listener's certificate and a one-use secret.
"""
from __future__ import annotations

import ipaddress
import logging
import secrets

from fastapi import Request

from tinyagentos.auth import _FORWARDING_HEADERS, is_console_origin
from tinyagentos.device_link_policy import TAILNET_V4, TAILNET_V6
from tinyagentos.events.bus import SystemEvent

logger = logging.getLogger(__name__)

SCAN_MAX_FAILURES = 5
EVENT_KIND = "device_pair_request"

SCAN_FIRST = (
    "scan the QR code with the device first: it is shown on your desktop when "
    "the device asks to pair"
)
_TOO_MANY = "Too many wrong codes were tried. Start pairing again on the device."
_NO_LISTENER = "This computer is not accepting small devices: its secure listener is off."
_WRONG_PLACE = (
    "Open taOS on this computer's own screen, or over a secure (https) or "
    "Tailscale connection, to see the QR code."
)


def limit_key(address: str) -> str:
    """An IPv4 address, or an IPv6 address's /64."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return address
    if ip.version == 4:
        return str(ip)
    if ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network((int(ip) >> 64 << 64, 64)))


def fingerprint_hex(app_state) -> str:
    """The device listener certificate's SHA-256 as 64 hex characters, or ""."""
    return (getattr(app_state, "device_tls_fingerprint", None) or "").replace(":", "")


def new_scan_secret() -> str:
    return secrets.token_urlsafe(32)  # 43 characters


def _tailnet(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip in (TAILNET_V4 if ip.version == 4 else TAILNET_V6)


def qr_connection_is_safe(request: Request) -> bool:
    """True over https, on the controller's own screen, or when both ends of the
    connection are tailnet addresses. A request relayed by a proxy counts only
    as https, and only when the owner has declared the proxy
    (``TAOS_TRUST_FORWARDED_PROTO``)."""
    from tinyagentos.routes.account_proxy import _trust_forwarded_proto

    headers = request.headers
    if any(headers.get(name) for name in _FORWARDING_HEADERS):
        return _trust_forwarded_proto() and (
            headers.get("x-forwarded-proto", "").strip().lower() == "https"
        )
    client = request.client.host if request.client else ""
    if request.url.scheme == "https" or is_console_origin(client, headers):
        return True
    server = request.scope.get("server")
    return bool(server) and _tailnet(str(server[0])) and _tailnet(client)


def qr_for(request: Request, record: dict) -> tuple[str | None, str | None]:
    """``(qr_text, reason it is unavailable)`` for a request waiting to be scanned."""
    if record["scan_failures"] >= SCAN_MAX_FAILURES:
        return None, _TOO_MANY
    fingerprint = fingerprint_hex(request.app.state)
    if not fingerprint:
        return None, _NO_LISTENER
    if not qr_connection_is_safe(request):
        return None, _WRONG_PLACE
    return f"taos-pair:1:{fingerprint}:{record['scan_secret']}", None


async def publish(app_state, record: dict, state: str) -> None:
    """Tell the owner's open desktops that a pairing request changed. The event
    names the request and its state, nothing else."""
    bus = getattr(app_state, "event_bus", None)
    owner = record.get("dialog_user")
    if bus is None or not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind=EVENT_KIND, source="devices", targets=["user"],
            payload={"id": record["id"], "state": state},
        ))
    except Exception:
        logger.warning("could not publish %s", EVENT_KIND, exc_info=True)


async def end_if_certificate_changed(app_state, record: dict) -> bool:
    """A request made under another certificate ends: the person starts again."""
    made_under = record.get("cert_fingerprint")
    if not made_under or made_under == fingerprint_hex(app_state):
        return False
    store = app_state.device_pair_requests
    if await store.set_decision(record["id"], "expired", decided_by="certificate changed"):
        await publish(app_state, record, "ended")
    return True


async def pairing_approval_refusal(app_state, decision: dict, value) -> str | None:
    """Why this answer may not be recorded yet, or None. Called by every place
    that records a Decision answer, before it records it."""
    meta = decision.get("metadata") or {}
    if meta.get("kind") != "device_pairing" or value != "approve":
        return None
    store = getattr(app_state, "device_pair_requests", None)
    record = await store.get(meta.get("pair_request_id") or "") if store else None
    if record is None or record["platform"] != "embedded":
        return None
    from tinyagentos.device_pair_requests_store import _live_status

    # An ended request mints nothing whatever the answer says.
    if _live_status(record) != "pending" or await end_if_certificate_changed(app_state, record):
        return None
    return None if record["scanned_ts"] else SCAN_FIRST
