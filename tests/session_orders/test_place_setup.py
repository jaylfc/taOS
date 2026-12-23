"""Orders for what is done as root inside a container: whom they are given to, how
often, and that the real root helper takes them for exactly that."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import pytest_asyncio

from .real_places import LIST, UUID, _real  # noqa: F401 (the fixture "real")
from tinyagentos.hub import identity
from tinyagentos.routes import session_place_setup as routes

pytestmark = pytest.mark.asyncio
SETUP, RESULT, AT = "/api/cluster/session-place/setup", "/api/cluster/session-place/setup-result", "https://192.0.2.7:6974"


async def ask(real, rid, do="setup", **kw):
    return await real.signed(SETUP, **{"id": rid, "instance_uuid": UUID, "do": do, "address": AT, **kw})


async def shown(real, rid):
    [got] = [p for p in await real.state.session_places.for_owner(real.w.uid) if p["id"] == rid]
    return got["state"], got.get("missing")


@pytest_asyncio.fixture
async def ticked(real):
    rid = await real.container()
    await real.w.device(places=(rid,))
    return rid


async def test_the_real_helper_takes_each_order_for_what_it_is(real, ticked, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("h", Path(__file__).parents[2] / "scripts/taos-collector-helper.py")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    etc = tmp_path / "a/b"
    etc.mkdir(parents=True)
    for d in (tmp_path / "a", etc):
        d.chmod(0o755)
    for name, text in (("hub", identity.public_identity()["signing_pubkey"]), ("worker", "box"), ("program", "x")):
        (etc / name).write_text(text)
        (etc / name).chmod(0o644)
    helper.KEY_FILE, helper.WORKER_FILE, helper.PROGRAM, helper.STATE_DIR = etc / "hub", etc / "worker", etc / "program", tmp_path / "s"
    monkeypatch.setattr(helper, "log", lambda _line: None)
    monkeypatch.setattr(helper, "instance_uuid", lambda *_: UUID)
    given = []
    monkeypatch.setattr(helper, "_incus", lambda args, data, timeout: (given.append(json.loads(data.split(b"\n")[0])), b'{"ok": true}')[1])
    for do, other in (("setup", helper.address), ("address", helper.setup)):
        order = (await ask(real, ticked, do)).json()
        with pytest.raises(helper.Refused):
            other(order)
        with pytest.raises(helper.Refused):
            helper.put({**order, "content": "x"})
        assert getattr(helper, do)(order)["ok"]
    assert [(g["do"], g["address"]) for g in given] == [("setup", AT), ("address", AT)]


async def test_only_for_a_container_that_is_ticked(real):
    rid = await real.container()
    for do in ("setup", "address"):
        assert (await ask(real, rid, do)).status_code == 404
    device = await real.w.device(places=(rid,))
    assert (await ask(real, rid)).status_code == 200
    await real.state.device_store.revoke(device["device_id"])
    real.w.clock.off = 7200
    assert (await ask(real, rid)).status_code == 404


@pytest.mark.parametrize("how", ["list off", "another instance", "given back", "another worker"])
async def test_not_for_one_that_is_not_served(real, ticked, how):
    if how == "list off":
        await real.state.app_containers.set_collector_off(ticked, True)
    if how == "given back":
        await real.w.admin.delete(f"/api/cluster/workers/box/containers/{ticked}")
    if how == "another worker":
        await real.pair("other")
    kw = {"instance_uuid": "2" * 36} if how == "another instance" else {}
    if how == "another instance":
        assert (await ask(real, ticked)).status_code == 200  # known from here on
        real.w.clock.off = 7200
    r = await real.signed(SETUP, name="other" if how == "another worker" else "box",
                          **{"id": ticked, "instance_uuid": UUID, "do": "setup", "address": AT, **kw})
    assert r.status_code == 404


async def test_a_new_address_reaches_one_that_only_waits_for_an_end(real, ticked, monkeypatch):
    async def ending(*_a):
        return "ending"
    await real.state.app_containers.set_collector_off(ticked, True)
    monkeypatch.setattr(routes, "settle", ending)
    assert (await ask(real, ticked, "address")).status_code == 200
    assert (await ask(real, ticked, "setup")).status_code == 404


async def test_not_often(real, ticked):
    assert (await ask(real, ticked)).status_code == 200
    assert (await ask(real, ticked)).status_code == 429
    assert (await ask(real, ticked, "address")).status_code == 200  # counts for itself
    real.w.clock.off = 3500
    assert (await ask(real, ticked)).status_code == 429
    real.w.clock.off = 3700
    assert (await ask(real, ticked)).status_code == 200
    await real.signed(RESULT, id=ticked, result="tuiui")
    real.w.clock.off += 500
    assert (await ask(real, ticked)).status_code == 429
    real.w.clock.off += 200
    assert (await ask(real, ticked)).status_code == 200  # somebody may have installed it


@pytest.mark.parametrize("kw", [{"address": "http://a"}, {"address": "https://a/x"}, {"address": "https://a\n"}, {"address": "https://a@b"},
                                {"do": "remove"}, {"extra": 1}])
async def test_what_is_not_asked_that_way(real, ticked, kw):
    assert (await ask(real, ticked, **kw)).status_code == 400


async def test_only_over_https(real, ticked):
    for path, body in ((SETUP, {"id": ticked, "instance_uuid": UUID, "do": "setup", "address": AT}), (RESULT, {"id": ticked, "result": "ok"})):
        assert (await real.signed(path, base="http://t", **body)).status_code == 403


async def test_the_owner_reads_what_is_missing(real, ticked):
    assert (await real.signed(RESULT, id=ticked, result="tuiui")).status_code == 404  # nothing was ordered
    await ask(real, ticked)
    assert (await real.signed(RESULT, id=ticked, result="<b>x</b>")).status_code == 400
    assert await shown(real, ticked) == ("setting-up", None)
    assert (await real.signed(RESULT, id=ticked, result="unfinished")).status_code == 200
    assert await shown(real, ticked) == ("setup-refused", "unfinished")
    assert (await real.signed(RESULT, id=ticked, result="tuiui")).status_code == 200
    assert await shown(real, ticked) == ("setup-refused", "tuiui")
    real.w.clock.off = 700
    await real.signed(LIST)
    assert (await shown(real, ticked))[0] != "setup-refused"  # the machine is off: that is what counts
    await ask(real, ticked)
    assert await shown(real, ticked) == ("setup-refused", "tuiui")
    await real.signed(RESULT, id=ticked, result="ok")
    assert (await shown(real, ticked))[0] != "setup-refused"
