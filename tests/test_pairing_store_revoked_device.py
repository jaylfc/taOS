"""A removed device that is paired again by hand becomes a worker (tsk-5do5ab)."""
import pytest

from tinyagentos.cluster.pairing_store import ClusterPairingStore


async def _store(tmp_path):
    s = ClusterPairingStore(tmp_path / "pairings.db")
    await s.init()
    return s


@pytest.mark.asyncio
async def test_manual_claim_upgrades_revoked_device_row_to_worker(tmp_path):
    s = await _store(tmp_path)
    # simulate a BLE-paired device row
    key = await s.register_device_key("box", known_device=False)
    assert key is not None
    row = await s._fetch_row("box")
    assert row["kind"] == "device"
    # revoke it (admin removed device)
    assert await s.revoke("box") is True
    # manual code pairing (admin re-pairs as worker)
    await s.manual_authorize("http://box:30900", "CODE1")
    got = await s.manual_claim("box", "CODE1")
    assert got is not None
    new_key, url = got
    assert url == "http://box:30900"
    row = await s._fetch_row("box")
    assert row["kind"] == "worker"
    assert row["revoked"] == 0
    assert row["blocked"] == 0
    # key is usable for HMAC auth
    assert await s.get_signing_key("box") == new_key
    await s.close()


@pytest.mark.asyncio
async def test_manual_claim_refuses_blocked_name_even_if_was_device(tmp_path):
    s = await _store(tmp_path)
    await s.register_device_key("box")
    assert await s.block("box") is True
    await s.manual_authorize("http://box:30900", "CODE2")
    got = await s.manual_claim("box", "CODE2")
    assert got is None
    row = await s._fetch_row("box")
    assert row["kind"] == "device"
    assert row["blocked"] == 1
    await s.close()


@pytest.mark.asyncio
async def test_register_device_key_still_makes_device_rows(tmp_path):
    s = await _store(tmp_path)
    key = await s.register_device_key("usb1")
    assert key is not None
    row = await s._fetch_row("usb1")
    assert row["kind"] == "device"
    await s.close()
