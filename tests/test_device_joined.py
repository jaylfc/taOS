"""Pairing, the device rights and the read routes together: a newly paired small
device holds the two default rights and nothing else."""
import base64
import hashlib

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.device_scopes import effective_scopes

_SECRET = bytes(32)


@pytest.mark.asyncio
async def test_a_newly_paired_small_device_has_the_two_defaults_only(client, app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as device:
        made = await device.post("/api/devices/pair-requests", json={
            "platform": "embedded", "display_name": "Slate",
            "poll_secret_sha256": hashlib.sha256(_SECRET).hexdigest()})
        assert made.status_code == 200, made.text
        pid = made.json()["pair_request_id"]
        cards = (await client.get("/api/decisions")).json()["items"]
        card = next(c for c in cards if (c.get("metadata") or {}).get("pair_request_id") == pid)
        store = app.state.device_pair_requests
        await store._db.execute(
            "UPDATE device_pair_requests SET scanned_ts = 1 WHERE id = ?", (pid,))
        await store._db.commit()
        r = await client.post(f"/api/decisions/{card['id']}/answer", json={"value": "approve"})
        assert r.status_code == 200, r.text
        proof = base64.urlsafe_b64encode(_SECRET).rstrip(b"=").decode()
        poll = await device.get(f"/api/devices/pair-requests/{pid}",
                                headers={"X-Taos-Pair-Secret": proof})
        assert poll.json()["status"] == "accepted", poll.text

    record = await app.state.device_pair_requests.get(pid)
    stored = await app.state.device_store.get(record["device_id"])
    assert effective_scopes(stored) == {"agents:read", "decisions:answer"}
    assert stored["scopes"] == "agents:read decisions:answer"
