"""Pairing by QR code, playing the device over a real TLS connection to the
device listener."""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import os
import random
import socket
import ssl

import httpx
import pytest
import uvicorn

_BASE = "/api/devices/pair-requests"


def _free_port() -> int:
    for port in random.sample(range(30000, 32768), 200):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("no free port in the taOS range")


class _Quiet(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):
        yield


@pytest.mark.asyncio
async def test_a_device_pairs_over_tls(client, app, monkeypatch):
    port = _free_port()
    monkeypatch.setenv("TAOS_DEVICE_TLS_PORT", str(port))
    server = _Quiet(uvicorn.Config(
        app, host="127.0.0.1", port=port, lifespan="off", log_level="warning",
        ssl_certfile=str(app.state.device_tls_cert_path),
        ssl_keyfile=str(app.state.device_tls_key_path)))
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            assert not task.done(), "the listener did not start"
            await asyncio.sleep(0.05)
        # The device has no CA: it pins the fingerprint from the QR code.
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        async with httpx.AsyncClient(
                verify=context, base_url=f"https://127.0.0.1:{port}") as device:
            mine = os.urandom(32)
            proof = {"X-Taos-Pair-Secret": base64.urlsafe_b64encode(mine).rstrip(b"=").decode()}
            made = await device.post(_BASE, json={
                "platform": "embedded", "display_name": "Slate",
                "poll_secret_sha256": hashlib.sha256(mine).hexdigest()})
            assert made.status_code == 200, made.text
            pid = made.json()["pair_request_id"]
            certificate = made.extensions["network_stream"].get_extra_info(
                "ssl_object").getpeercert(binary_form=True)

            # what the owner's screen shows, and the device's camera reads
            shown = (await client.get(f"{_BASE}/active")).json()["request"]
            scheme, version, fingerprint, secret = shown["qr_text"].split(":")
            assert (scheme, version) == ("taos-pair", "1")
            assert fingerprint == hashlib.sha256(certificate).hexdigest()

            early = await client.post(f"{_BASE}/{pid}/decision", json={"approve": True})
            assert early.status_code == 409, early.text

            scanned = await device.post(
                f"{_BASE}/{pid}/scan", json={"scan_secret": secret}, headers=proof)
            assert (scanned.status_code, scanned.json()) == (200, {"status": "scanned"})
            approved = await client.post(f"{_BASE}/{pid}/decision", json={"approve": True})
            assert approved.json() == {"status": "accepted"}, approved.text

            got = (await device.get(f"{_BASE}/{pid}", headers=proof)).json()
            token = {"Authorization": f"Bearer {got['scoped_token']}"}
            gone = await device.delete("/api/device/v1/self", headers=token)
            assert gone.status_code == 204, gone.text
            again = await device.delete("/api/device/v1/self", headers=token)
            assert again.status_code == 401
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=15)
