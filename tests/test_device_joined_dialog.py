"""The owner's pairing dialog can switch on the two rights when it approves."""
import base64
import hashlib

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.device_scopes import effective_scopes

_SECRET = bytes(32)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["qr", "pin"])
async def test_the_dialog_approves_with_the_rights_switched_on(client, app, method):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as device:
        made = await device.post("/api/devices/pair-requests", json={
            "platform": "embedded", "display_name": "Slate", "pair_method": method,
            "poll_secret_sha256": hashlib.sha256(_SECRET).hexdigest()})
        assert made.status_code == 200, made.text
    pid = made.json()["pair_request_id"]
    store = app.state.device_pair_requests
    body = {"approve": True, "device_rights": ["sessions:read", "tasks:read", "chat:send"]}
    url = f"/api/devices/pair-requests/{pid}/decision"
    early = await client.post(url, json=body)
    assert early.status_code == 409, early.text  # not before the device has scanned
    await store._db.execute(
        "UPDATE device_pair_requests SET scanned_ts = 1 WHERE id = ?", (pid,))
    await store._db.commit()
    r = await client.post(url, json=body)
    assert r.status_code == 200, r.text
    stored = await app.state.device_store.get((await store.get(pid))["device_id"])
    assert effective_scopes(stored) == {
        "agents:read", "decisions:answer", "sessions:read", "tasks:read"}
