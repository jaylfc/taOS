"""Every open page of the owner, web or native, hears what happens to a request:
each has its own subscription to the owner's event channel."""
from __future__ import annotations

import pytest
import pytest_asyncio

from helpers.pair_qr import (
    _BASE,
    _answer,
    _ask,
    _at,
    _card,
    _owner,
    _proof,
    _record_events,
    _scan,
    _secret_of,
    _view,
)


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app) as c:
        yield c


async def _two_pages(app):
    _record_events(app)  # makes the bus when there is no lifespan
    channel = f"user:{_owner(app)}"
    return [await app.state.event_bus.subscribe(channel) for _ in range(2)]


def _heard(pages):
    heard = []
    for queue in pages:
        got = []
        while not queue.empty():
            event = queue.get_nowait()
            if event.kind == "device_pair_request":
                got.append((event.payload["id"], event.payload["state"]))
        heard.append(got)
    assert heard[0] == heard[1]
    return heard[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["approve", "deny", "close", "decisions"])
async def test_every_page_hears_each_answer(client, app, device, how):
    pages = await _two_pages(app)
    pid = await _ask(device)
    assert _heard(pages) == [(pid, "new")]
    await _scan(device, pid, _secret_of(await _view(client, pid)))
    assert _heard(pages) == [(pid, "scanned")]
    if how == "decisions":
        await _answer(client, await _card(client, pid))
    else:
        await client.post(f"{_BASE}/{pid}/decision",
                          json={"approve": how == "approve", "closed": how == "close"})
    assert _heard(pages) == [(pid, "ended")]


@pytest.mark.asyncio
async def test_every_page_hears_a_replacement_and_a_lock(client, app, device):
    pages = await _two_pages(app)
    first = await _ask(device)
    second = await _ask(device, 1)
    assert _heard(pages) == [(first, "new"), (first, "ended"), (second, "new")]
    for _ in range(7):
        await device.post(f"{_BASE}/{second}/scan", json={"scan_secret": "x"}, headers=_proof(1))
    assert _heard(pages) == [(second, "locked")]
