"""Shared steps of the QR pairing tests: the device, the owner and the events."""
from __future__ import annotations

import base64
import hashlib

from httpx import ASGITransport, AsyncClient

_BASE = "/api/devices/pair-requests"
_ACTIVE = f"{_BASE}/active"
_DEVICE = "https://testserver:6974"
_HEX = "0123456789abcdef"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _raw(n=0) -> bytes:
    return bytes([n + 1]) * 32


def _proof(n=0) -> dict:
    return {"X-Taos-Pair-Secret": _b64(_raw(n))}


def _at(app, base=_DEVICE, address="198.51.100.7", **kw):
    return AsyncClient(
        transport=ASGITransport(app=app, client=(address, 40000)), base_url=base, **kw)


async def _ask(c, n=0, platform="embedded", name="Slate", **extra):
    r = await c.post(_BASE, json={
        "platform": platform, "display_name": name,
        "poll_secret_sha256": hashlib.sha256(_raw(n)).hexdigest(), **extra})
    assert r.status_code == 200, r.text
    return r.json()["pair_request_id"]


async def _active(client):
    r = await client.get(_ACTIVE)
    assert r.status_code == 200, r.text
    return r.json()["request"]


async def _view(client, pid):
    request = await _active(client)
    assert request and request["id"] == pid, request
    return request


async def _decide(client, pid, approve):
    return await client.post(f"{_BASE}/{pid}/decision", json={"approve": approve})


def _record_events(app):
    from tinyagentos.events.bus import EventBus

    if getattr(app.state, "event_bus", None) is None:  # made by the lifespan
        app.state.event_bus = EventBus()
    seen = []
    original = app.state.event_bus.publish_to

    async def record(channel, event):
        seen.append((channel, event.kind, dict(event.payload)))
        await original(channel, event)

    app.state.event_bus.publish_to = record
    return seen


def _pairing_events(seen):
    return [(p["id"], p["state"]) for _, kind, p in seen if kind == "device_pair_request"]


def _secret_of(view) -> str:
    return view["qr_text"].rsplit(":", 1)[1]


async def _scan(device, pid, scan_secret, n=0):
    return await device.post(
        f"{_BASE}/{pid}/scan", json={"scan_secret": scan_secret}, headers=_proof(n))


async def _card(client, pid):
    items = (await client.get("/api/decisions")).json()["items"]
    return next(d for d in items if (d.get("metadata") or {}).get("pair_request_id") == pid)


async def _answer(c, card, value="approve", **kw):
    return await c.post(f"/api/decisions/{card['id']}/answer", json={"value": value}, **kw)


def _owner(app):
    return app.state.auth.find_user("admin")["id"]


async def _devices(app):
    return await app.state.device_store.list_for_user(_owner(app))


async def _refused_token(app, response, card):
    """A token or a device never answers a pairing card, scanned or not."""
    assert response.status_code == 403, response.text
    assert "signed-in" in response.json()["error"]
    assert (await app.state.decision_store.get(card["id"]))["status"] == "pending"
    assert [d["platform"] for d in await _devices(app)] in ([], ["ios"])  # only the asking phone


async def _still_locked(app, response, card):
    assert response.status_code == 409, response.text
    assert "QR code" in response.json()["error"]
    assert (await app.state.decision_store.get(card["id"]))["status"] == "pending"
    assert await _devices(app) == []


