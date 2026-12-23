"""Pairing a small (embedded) device by QR code or PIN: the rules shared by the
pair routes, the owner's dialog routes and every place that answers a Decision.

A new ``embedded`` request shows a code on the owner's desktop, and only after
the device has sent it back can the owner approve. A device with a camera scans
a QR code, whose text carries the SHA-256 of the device listener's certificate
and a one-use secret. A device without one asks for a PIN, which the owner types
on it; a PIN proves nothing about the controller to the device.
"""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import secrets
import socket

import psutil
from fastapi import Request

from tinyagentos.auth import _FORWARDING_HEADERS, is_console_origin
from tinyagentos.device_link_policy import TAILNET_V4, TAILNET_V6
from tinyagentos.device_scopes import device_tls_port
from tinyagentos.events.bus import SystemEvent
from tinyagentos.notification_queries import open_from_source

logger = logging.getLogger(__name__)

SCAN_MAX_FAILURES = 5
EVENT_KIND = "device_pair_request"

PAIR_METHODS = ("qr", "pin")

SCAN_FIRST = {
    "qr": "scan the QR code with the device first: it is shown on your desktop "
          "when the device asks to pair",
    "pin": "type the PIN on the device first: it is shown on your desktop when "
           "the device asks to pair",
}
_NO_LISTENER = "This computer is not accepting small devices: its secure listener is off."
_WRONG_PLACE = (
    "Open taOS on the computer it runs on, or in the taOS desktop, to see the {what}."
)


_LOCAL_V6 = tuple(ipaddress.ip_network(n) for n in ("::1/128", "fc00::/7", "fe80::/10"))


def exact_address(address: str) -> str:
    """One address in one spelling: no zone, an IPv4-mapped one as IPv4."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return address
    mapped = getattr(ip, "ipv4_mapped", None)
    return str(mapped or ip)


def _own_networks() -> list:
    """The IPv6 /64 networks this controller has an address in."""
    return [
        ipaddress.ip_network(f"{a.address.split('%', 1)[0]}/64", strict=False)
        for addresses in psutil.net_if_addrs().values()
        for a in addresses
        if a.family == socket.AF_INET6
    ]


def limit_key(address: str) -> str:
    """What requests are counted by. A caller on a local network (link-local,
    ULA or one of our own /64s) is counted by its exact address, any other
    IPv6 caller by its /64, so that it cannot take a new address each time."""
    exact = exact_address(address)
    try:
        ip = ipaddress.ip_address(exact)
    except ValueError:
        return exact
    if ip.version == 4 or any(ip in n for n in _LOCAL_V6) or any(ip in n for n in _own_networks()):
        return exact
    return str(ipaddress.ip_network((int(ip) >> 64 << 64, 64)))


def relayed(request: Request) -> bool:
    """True when the connection is a proxy's: several devices share its address."""
    return any(h in request.headers for h in _FORWARDING_HEADERS)


def fingerprint_hex(app_state) -> str:
    """The device listener certificate's SHA-256 as 64 hex characters, or ""."""
    return (getattr(app_state, "device_tls_fingerprint", None) or "").replace(":", "")


def new_scan_secret() -> str:
    return secrets.token_urlsafe(32)  # 43 characters


def new_pin(avoid: str) -> str:
    """Six digits, leading zeros allowed, never *avoid* (the code the creating
    caller was given)."""
    while True:
        pin = f"{secrets.randbelow(1_000_000):06d}"
        if pin != avoid:
            return pin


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


def secure_port(request: Request) -> int | None:
    """The https port of this same taOS, for a page that may not show the code.
    None when the code may be shown here, behind a proxy (the port may not be
    reachable there) or when the listener is off."""
    if qr_connection_is_safe(request) or relayed(request):
        return None
    port = device_tls_port()
    if not fingerprint_hex(request.app.state) or port == getattr(request.app.state, "main_port", None):
        return None
    return port or None


def code_for(request: Request, record: dict) -> tuple[str | None, str | None]:
    """``(what to show, reason it cannot be shown)`` for a request waiting for
    its code: the QR text, or the PIN."""
    fingerprint = fingerprint_hex(request.app.state)
    if not fingerprint:
        return None, _NO_LISTENER
    pin = record["pair_method"] == "pin"
    if not qr_connection_is_safe(request):
        return None, _WRONG_PLACE.format(what="PIN" if pin else "QR code")
    code = record["scan_secret"]
    if not code:  # the controller restarted: codes are never written to disk
        return None, "This code is gone. Start pairing again on the device."
    return (code if pin else f"taos-pair:1:{fingerprint}:{code}"), None


def pair_ref(pair_request_id: str) -> str:
    """What a toast is matched to its request by. Notifications are readable
    more widely than the request id is told, so they carry this instead."""
    return hashlib.sha256(pair_request_id.encode()).hexdigest()[:16]


async def retire_notifications(app_state, owner: str) -> bool:
    """A request that was answered, ended, locked or ran out takes its
    notification with it, so no toast or bell entry outlives it. False when
    that failed and has to be tried again."""
    notifs = getattr(app_state, "notifications", None)
    if notifs is None or not owner:
        return True
    try:
        waiting = {pair_ref(i) for i in await app_state.device_pair_requests.waiting_ids(owner)}
        for row in await open_from_source(notifs, owner, "pair_requests"):
            ref = row["data"].get("pair_ref")
            if ref and ref not in waiting:
                await notifs.archive(row["id"], owner)
    except Exception:
        logger.warning("could not retire pairing notifications", exc_info=True)
        return False
    return True


async def publish(app_state, record: dict, state: str) -> None:
    """Tell the owner's open desktops that a pairing request changed. The event
    names the request, its toast reference and its state, nothing else."""
    bus = getattr(app_state, "event_bus", None)
    owner = record.get("dialog_user")
    if state in ("ended", "locked"):  # before the event: pages refetch on it
        await retire_notifications(app_state, owner)
    if bus is None or not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind=EVENT_KIND, source="devices", targets=["user"],
            payload={"id": record["id"], "ref": pair_ref(record["id"]), "state": state},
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
    if meta.get("kind") == "collector_request":
        from tinyagentos.request_sweep import collector_refusal  # imports this module

        return await collector_refusal(app_state, decision, value)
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
    return None if record["scanned_ts"] else SCAN_FIRST[record["pair_method"]]
