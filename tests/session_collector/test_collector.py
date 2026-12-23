"""The collector as it runs: a real child process for tuiui, the real
controller app for the other end, and a device reading the result."""
from __future__ import annotations

import asyncio
import json
import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from .conftest import READY, app_line, hello

CREDS = "/api/coding-sessions/collector/credentials"


@pytest_asyncio.fixture
async def rig(app, client, fake_tuiui):
    from tinyagentos.session_collector.run import Collector

    await app.state.coding_live_store.init()
    app.state.device_tls_running = lambda: True  # no credential without the listener
    made = (await client.post(CREDS, json={"machine": "workbench"})).json()
    await client.post(f"{CREDS}/{made['collector_id']}/approve")
    uid = app.state.auth.find_user("admin")["id"]
    device = await app.state.device_store.register(
        user_id=uid, platform="linux", scopes={"sessions:read"})
    bodies: list[dict] = []
    seen_requests: list = []

    async def record(request):
        bodies.append(json.loads(request.content))
        seen_requests.append(request)

    http = AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver",
                       headers={"Authorization": f"Bearer {made['credential']}"},
                       event_hooks={"request": [record]})

    class Rig:
        tuiui = fake_tuiui
        sent = bodies
        requests = seen_requests
        store = app.state.coding_live_store
        collector_id = made["collector_id"]
        created = made
        controller = app
        user_id = uid
        task = None

        def start(self, **kw):
            opts = dict(tuiui=str(fake_tuiui.path), min_gap=0.02, heartbeat=0.3,
                        retry_after=0.05, restart_after=0.05, silence=5.0)
            opts.update(kw)
            self.task = asyncio.ensure_future(Collector(http, **opts).run())

        async def rows(self):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
                r = await c.get("/api/device/v1/coding-sessions",
                                headers={"Authorization": f"Bearer {device['scoped_token']}"})
            assert r.status_code == 200, r.text
            return r.json()["sessions"]

        async def until(self, check, seconds=30.0):
            end = asyncio.get_running_loop().time() + seconds
            while True:
                got = await self.rows()
                if check(got):
                    return got
                assert not self.task.done(), self.task
                assert asyncio.get_running_loop().time() < end, (got, bodies[-3:])
                await asyncio.sleep(0.05)

    r = Rig()
    yield r
    if r.task is not None:
        r.task.cancel()
        await asyncio.gather(r.task, return_exceptions=True)
    await http.aclose()
    await app.state.coding_live_store.close()


def _by_project(rows):
    return {s["project"]: (s["state"], s["id"]) for s in rows}


@pytest.mark.asyncio
async def test_list_then_changes_then_gone(rig):
    rig.tuiui.say(hello(), app_line(1), app_line(2, tool_cwd="/srv/x/other", state="blocked"),
                  app_line(3, tool=None), READY)
    rig.start()
    first = _by_project(await rig.until(lambda r: len(r) == 2))
    assert {k: v[0] for k, v in first.items()} == {"website": "working", "other": "waiting"}
    assert rig.sent[0]["full"] is True
    rig.tuiui.say(app_line(1, state="idle"), {"event": "gone", "id": 2, "pid": 4100, "started": 1})
    after = _by_project(await rig.until(lambda r: len(r) == 1 and r[0]["state"] == "idle"))
    assert after["website"][1] == first["website"][1]
    assert any(not b["full"] and b["gone"] for b in rig.sent)
    # a tool that ends in a shell that stays open
    rig.tuiui.say(app_line(1, tool=None))
    await rig.until(lambda r: r == [])
    text = json.dumps(rig.sent)
    assert "sentinel" not in text and "/srv" not in text and "/run" not in text


@pytest.mark.asyncio
async def test_heartbeats_keep_the_row_without_changes(rig):
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.start()
    await rig.until(lambda r: len(r) == 1)
    await asyncio.sleep(1.0)
    assert [b for b in rig.sent if not b["full"] and not b["sessions"] and not b["gone"]]


@pytest.mark.asyncio
async def test_exit_5_starts_again_without_a_double(rig):
    rig.tuiui.say(hello(), app_line(1), READY, {"event": "server_gone"}, {"exit": 5})
    rig.tuiui.say(hello(pid=999), app_line(1, tool_cwd="/srv/x/second-run"), READY, run=2)
    rig.start()
    rows = await rig.until(lambda r: [s["project"] for s in r] == ["second-run"])
    assert len(rows) == 1 and rig.tuiui.starts() == 2


@pytest.mark.asyncio
async def test_exit_1_tries_later_and_does_not_invent_an_ending(rig):
    """The app server stopped answering: the app is not known to be gone."""
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.start()
    first = await rig.until(lambda r: len(r) == 1)
    rig.tuiui.say({"exit": 1})
    unknown = await rig.until(lambda r: r and r[0]["state"] == "unknown")
    assert unknown[0]["id"] == first[0]["id"]
    rig.tuiui.say(hello(), READY, run=2)
    await rig.until(lambda r: r == [])


@pytest.mark.asyncio
async def test_a_silent_stream_is_started_again(rig):
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.tuiui.say(hello(), READY, run=2)
    rig.start(silence=1.0)
    await rig.until(lambda r: len(r) == 1)
    await rig.until(lambda r: r == [])
    assert rig.tuiui.starts() >= 2


@pytest.mark.asyncio
async def test_two_instances_make_one_full_list(rig, tmp_path):
    other = str(tmp_path / "private")
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.tuiui.say(hello(instance=other), app_line(1, tool="grok"), READY, instance="private")
    rig.start(instances=[None, other])
    rows = await rig.until(lambda r: len(r) == 2)
    assert {s["tool"] for s in rows} == {"claude", "grok"}


@pytest.mark.asyncio
async def test_after_a_refusal_the_next_message_is_full(rig):
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.start(heartbeat=60)  # nothing is sent unless the list changes
    await rig.until(lambda r: len(r) == 1)
    await rig.store.mark_refused(
        rig.collector_id, (await rig.store.by_credential(rig.created["credential"]))["syncs"])
    assert [r["online"] for r in await rig.rows()] == [False]  # it was refused
    before = len(rig.sent)
    rig.tuiui.say(app_line(1, state="idle"))
    await rig.until(lambda r: r and r[0]["online"] and r[0]["state"] == "idle")
    assert [b["full"] for b in rig.sent[before:]] == [False, True]


def test_credential_file_and_plain_http_are_checked(tmp_path):
    from tinyagentos.session_collector.address import check_url
    from tinyagentos.session_collector.credential import read_credential

    path = tmp_path / "credential"
    path.write_text("taoscol_abc\n")
    os.chmod(path, 0o644)
    with pytest.raises(SystemExit):
        read_credential(path)
    os.chmod(path, 0o600)
    assert read_credential(path) == ("taoscol_abc", None, None)
    assert check_url("https://taos.example", False) == "https://taos.example"
    assert check_url("http://localhost:6969/", True) == "http://localhost:6969"
    for bad in ("http://taos.example:6969", "ftp://x", "taos.example"):
        with pytest.raises(SystemExit):
            check_url(bad, True)


@pytest.mark.asyncio
async def test_a_controller_that_moved_gets_a_full_list_with_the_same_credential(rig, tmp_path):
    from tinyagentos.session_collector.address import controller_address

    where = tmp_path / "controller"
    where.write_text("https://old.example\n")
    os.chmod(where, 0o600)

    async def accepts(url):  # stands for the certificate check, see test_pinned.py
        return url == "https://new.example"

    rig.tuiui.say(hello(), app_line(1), READY)
    rig.start(address=controller_address(None, where, False), accepts=accepts)
    await rig.until(lambda r: len(r) == 1)
    assert rig.requests[-1].url.host == "old.example"
    where.write_text("https://new.example\n")
    seen = len(rig.requests)
    await rig.until(lambda r: any(q.url.host == "new.example" for q in rig.requests))
    moved = next(i for i, q in enumerate(rig.requests) if i >= seen and q.url.host == "new.example")
    assert rig.sent[moved]["full"] is True
    assert rig.requests[moved].headers["authorization"] == rig.requests[0].headers["authorization"]


@pytest.mark.asyncio
async def test_a_declined_address_never_gets_a_request(rig, tmp_path):
    from tinyagentos.session_collector.address import controller_address

    where = tmp_path / "controller"
    where.write_text("https://old.example\n")
    os.chmod(where, 0o600)

    async def accepts(url):
        return False

    rig.tuiui.say(hello(), app_line(1), READY)
    rig.start(address=controller_address(None, where, False), accepts=accepts)
    await rig.until(lambda r: len(r) == 1)
    where.write_text("https://other.example\n")
    rig.tuiui.say(app_line(1, state="idle"))
    await rig.until(lambda r: r[0]["state"] == "idle")
    assert {q.url.host for q in rig.requests} == {"old.example"}


def test_the_address_file_is_checked_and_a_bad_edit_keeps_the_last(tmp_path):
    from tinyagentos.session_collector.address import controller_address

    where = tmp_path / "controller"
    where.write_text("https://one.example")
    os.chmod(where, 0o666)
    current = controller_address(None, where, False)
    assert current() is None  # anyone could redirect the collector
    os.chmod(where, 0o600)
    assert current() == "https://one.example"
    for bad in ("http://plain.example", ""):
        where.write_text(bad)
        assert current() == "https://one.example"
    where.write_text("https://two.example/")
    assert current() == "https://two.example"
