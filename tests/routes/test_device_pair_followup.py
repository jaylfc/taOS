"""A device unpaired or a request gone in the middle of a scan, and how often
the dialog's poll reads the notifications."""
from __future__ import annotations

import pytest
import pytest_asyncio

from helpers.pair_qr import _ACTIVE, _ask, _at, _decide, _scan, _secret_of, _view


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["while the code is stored", "after it"])
async def test_a_request_removed_during_the_scan_is_no_500(client, app, device, monkeypatch, when):
    store = app.state.device_pair_requests
    pid = await _ask(device)
    secret = _secret_of(await _view(client, pid))
    real = store.record_scan

    async def gone():
        await store._db.execute("DELETE FROM device_pair_requests WHERE id = ?", (pid,))
        await store._db.commit()

    async def racing(request_id, code):
        if when == "after it":
            await real(request_id, "wrong")
            await gone()
            return "wrong"
        execute = store._db.execute

        async def removed_first(sql, *args):
            if sql.startswith("UPDATE device_pair_requests SET scanned_ts"):
                monkeypatch.setattr(store._db, "execute", execute)
                await gone()
            return await execute(sql, *args)

        monkeypatch.setattr(store._db, "execute", removed_first)
        return await real(request_id, code)

    monkeypatch.setattr(store, "record_scan", racing)
    assert (await _scan(device, pid, secret)).status_code == 403


@pytest.mark.asyncio
async def test_the_poll_reads_notifications_only_while_something_is_open(
        client, app, device, monkeypatch):
    reads = []
    from tinyagentos import device_pairing_qr

    real = device_pairing_qr.open_from_source

    async def counted(*args, **kwargs):
        reads.append(1)
        return await real(*args, **kwargs)

    monkeypatch.setattr(device_pairing_qr, "open_from_source", counted)

    async def poll():
        before = len(reads)
        assert (await client.get(_ACTIVE)).status_code == 200
        return len(reads) - before

    await poll()  # the first after a start looks once
    assert await poll() == 0
    pid = await _ask(device)
    assert await poll() == 1
    await _decide(client, pid, False)
    await poll()  # once more, for what just ended
    assert await poll() == 0


@pytest.mark.asyncio
async def test_a_request_removed_while_it_is_decided_is_no_500(client, app, device, monkeypatch):
    from tinyagentos.routes import device_pair_dialog

    store = app.state.device_pair_requests
    pid = await _ask(device)
    await _view(client, pid)
    real = device_pair_dialog.answer_decision

    async def then_removed(*args, **kwargs):
        answered = await real(*args, **kwargs)
        await store._db.execute("DELETE FROM device_pair_requests WHERE id = ?", (pid,))
        await store._db.commit()
        return answered

    monkeypatch.setattr(device_pair_dialog, "answer_decision", then_removed)
    r = await _decide(client, pid, False)
    assert r.status_code == 200 and r.json() == {"status": "denied"}, r.text


@pytest.mark.asyncio
async def test_the_answer_says_the_state_the_web_dialog_waits_for(client, app, device):
    """decidePairing() in device-pairing.ts takes only "accepted" as success."""
    pid = await _ask(device)
    secret = _secret_of(await _view(client, pid))
    assert (await _scan(device, pid, secret)).status_code == 200
    r = await _decide(client, pid, True)
    assert r.status_code == 200 and r.json() == {"status": "accepted"}, r.text
