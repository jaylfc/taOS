"""A bad address file, a bad line from tuiui or an odd value must neither stop
the collector nor leave old rows looking live."""
from __future__ import annotations

import asyncio
import json
import logging
import os

import httpx
import pytest

from .conftest import READY, app_line, hello
from .test_collector import rig  # noqa: F401  (fixture)


def _address_file(tmp_path, text="https://one.example"):
    where = tmp_path / "controller"
    where.write_text(text)
    os.chmod(where, 0o600)
    return where


def _current(where):
    from tinyagentos.session_collector.address import controller_address

    return controller_address(None, where, False)


@pytest.mark.parametrize("bad", [
    b"\xff\xfe", b"https://[", b"https://two.example\nhttps://three.example",
    b"https://name:word@two.example", b"https://two.example:99999", b"", b"x" * 100_000,
], ids=["not-utf8", "bracket", "two-lines", "user-info", "port", "empty", "huge"])
def test_a_bad_address_keeps_the_last_and_says_so_once(tmp_path, caplog, bad):
    where = _address_file(tmp_path)
    current = _current(where)
    where.write_bytes(bad)
    with caplog.at_level(logging.WARNING):
        assert [current(), current(), current()] == ["https://one.example"] * 3
    assert len(caplog.records) == 1 and "\n" not in caplog.records[0].getMessage()


@pytest.mark.parametrize("break_it", ["missing", "symlink", "other-owner", "fifo"])
def test_only_a_regular_file_of_this_user_is_read(tmp_path, monkeypatch, break_it):
    where = _address_file(tmp_path)
    current = _current(where)
    where.unlink()
    other = tmp_path / "other"
    other.write_text("https://two.example")
    os.chmod(other, 0o600)
    if break_it == "symlink":
        where.symlink_to(other)
    elif break_it == "other-owner":
        other.rename(where)
        uid = os.geteuid()
        monkeypatch.setattr(os, "geteuid", lambda: uid + 1)
    elif break_it == "fifo":
        os.mkfifo(where, 0o600)
    if break_it == "fifo":
        # reading a pipe with no writer must not block the collector
        assert current() == "https://one.example"
    else:
        assert current() == "https://one.example"


def test_no_usable_address_at_start_waits_instead_of_ending(tmp_path):
    where = _address_file(tmp_path, "")
    current = _current(where)
    assert current() is None
    where.write_text("https://one.example")
    assert current() == "https://one.example"


def test_plain_http_is_for_this_machine_only():
    from tinyagentos.session_collector.address import check_url

    for url in ("http://taos.example:6969", "http://192.168.example"):
        with pytest.raises(SystemExit):
            check_url(url, True)
    with pytest.raises(SystemExit):
        check_url("http://127.0.0.1:6969", False)
    assert check_url("http://127.0.0.1:6969", True) == "http://127.0.0.1:6969"
    with pytest.raises(SystemExit):  # nothing to check a pinned certificate against
        check_url("http://127.0.0.1:6969", True, pinned=True)


@pytest.mark.asyncio
async def test_a_bad_address_file_does_not_stop_the_collector(rig, tmp_path):  # noqa: F811
    where = _address_file(tmp_path)
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.start(address=_current(where))
    await rig.until(lambda r: len(r) == 1)
    where.write_bytes(b"\xff\xfe")
    rig.tuiui.say(app_line(1, state="idle"))
    await rig.until(lambda r: r[0]["state"] == "idle")
    assert not rig.task.done()


@pytest.mark.parametrize("bad", [
    "[" * 200_000, "not json", "[1]", '{"event": 5}', '{"event": "app", "app": 7}',
], ids=["deep", "text", "array", "event", "app"])
@pytest.mark.asyncio
async def test_one_bad_line_is_dropped_and_the_list_goes_on(rig, caplog, bad):  # noqa: F811
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.tuiui.raw(bad)
    rig.tuiui.say(app_line(1, state="idle"))
    rig.start()
    await rig.until(lambda r: r and r[0]["state"] == "idle", seconds=10)
    assert rig.tuiui.starts() == 1
    assert "dropped" in caplog.text


@pytest.mark.parametrize("over", [{"server": ["x"]}, {"instance": "\udcff"}],
                         ids=["server", "instance"])
@pytest.mark.asyncio
async def test_an_odd_hello_does_not_end_the_watching(rig, over):  # noqa: F811
    rig.tuiui.say({**hello(), **over}, app_line(1), READY)
    rig.start()
    await rig.until(lambda r: len(r) == 1, seconds=10)
    rig.tuiui.say(app_line(1, state="idle"))
    await rig.until(lambda r: r[0]["state"] == "idle", seconds=10)


@pytest.mark.parametrize("flood", ["not json", '{"event": "ping"}'], ids=["garbage", "no-ready"])
@pytest.mark.asyncio
async def test_a_stream_that_stays_unusable_does_not_stay_working(rig, flood):  # noqa: F811
    rig.tuiui.say(hello(), app_line(1), READY)
    if flood != "not json":
        rig.tuiui.say(hello())  # a second listing that never gets to `ready`
    rig.tuiui.say({"flood": flood})
    rig.start(silence=1.0, retry_after=0.5)
    await rig.until(lambda r: r and r[0]["state"] == "unknown", seconds=15)
    assert not rig.task.done()


@pytest.mark.parametrize("state", ["x" * 300_000, "sentinel state", "two\nlines", ["working"], 7, None])
def test_only_a_known_state_leaves_the_machine(state):
    from tinyagentos.session_collector.translate import wire_row

    got = wire_row(app_line(state=state)["app"], "inst", "run", home="/home/sentinel-user")
    assert got["state"] == "unknown"
    assert len(json.dumps(got)) < 400


@pytest.mark.parametrize("folder", ["/var/home/sentinel-user", "/data/sentinel-user", "/var/home/other"])
def test_a_user_name_is_never_the_project(folder):
    from tinyagentos.session_collector.translate import wire_row

    got = wire_row(app_line(tool_cwd=folder)["app"], "inst", "run", home="/home/sentinel-user")
    assert got["project"] is None


@pytest.mark.asyncio
async def test_a_redirect_is_never_followed():
    from tinyagentos.session_collector.run import Collector

    hosts = []

    def answer(request):
        hosts.append(request.url.host)
        return httpx.Response(307, headers={"location": "https://other.example/x"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer),
                                 base_url="https://one.example",
                                 follow_redirects=True) as http:
        collector = Collector(http)
        collector.instances = []
        await asyncio.wait_for(collector._send_once(), 5)
    assert hosts == ["one.example"]


def test_a_program_writes_the_credential_file_in_one_go(tmp_path):
    from tinyagentos.session_collector.credential import read_credential, write_credential

    path = tmp_path / "new" / "collector-credential"
    pin = ":".join(["ab"] * 32)
    write_credential(path, "taoscol_abc", pin, 6974)
    assert path.stat().st_mode & 0o777 == 0o600
    assert read_credential(path) == ("taoscol_abc", "ab" * 32, 6974)
    write_credential(path, "taoscol_def")  # replaces the whole file
    assert read_credential(path) == ("taoscol_def", None, None)
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    for bad in (("abc", pin), ("taoscol_abc", "zz"), ("taoscol_a\nb", pin),
                ("taoscol_abc", pin, 0), ("taoscol_abc", None, 6974)):
        with pytest.raises(SystemExit):
            write_credential(path, *bad)


def test_what_the_controller_hands_out_is_what_the_collector_keeps(rig, tmp_path):  # noqa: F811
    from tinyagentos.session_collector.address import check_url
    from tinyagentos.session_collector.credential import read_credential, write_credential

    made = rig.created
    path = tmp_path / "collector-credential"
    write_credential(path, made["credential"], made["server_cert_fingerprint"], made["tls_port"])
    _, pin, port = read_credential(path)
    assert pin == rig.controller.state.device_tls_fingerprint.replace(":", "")
    for given in ("https://taos.example", "https://[2001:db8::1]"):
        assert check_url(given, False, pinned=True, tls_port=port) == f"{given}:{port}"
    assert check_url("https://taos.example:443", False, tls_port=port).endswith(":443")


_NO_SUCH_HOSTS = ["https://a..example", "https://.example", f"https://{'a' * 70}.example"]
_HOST_IDS = ["empty-label", "leading-dot", "long-label"]


@pytest.mark.parametrize("bad", _NO_SUCH_HOSTS, ids=_HOST_IDS)
@pytest.mark.asyncio
async def test_a_host_name_that_cannot_exist_is_not_shown_the_pin(bad):
    from tinyagentos.session_collector.pinning import pinned_context, shows_pin

    assert await shows_pin(bad, pinned_context("ab" * 32)) is False


@pytest.mark.parametrize("bad", _NO_SUCH_HOSTS, ids=_HOST_IDS)
@pytest.mark.asyncio
async def test_a_host_name_that_cannot_exist_does_not_stop_the_collector(rig, tmp_path, bad):  # noqa: F811
    from tinyagentos.session_collector.pinning import pinned_context, shows_pin

    context = pinned_context("ab" * 32)

    async def accepts(url):
        return await shows_pin(url, context)

    where = _address_file(tmp_path)
    rig.tuiui.say(hello(), app_line(1), READY)
    rig.start(address=_current(where), accepts=accepts)
    await rig.until(lambda r: len(r) == 1)
    where.write_text(bad)
    rig.tuiui.say(app_line(1, state="idle"))
    await rig.until(lambda r: r[0]["state"] == "idle", seconds=15)
    assert not rig.task.done()
    assert {q.url.host for q in rig.requests} == {"one.example"}


@pytest.mark.asyncio
async def test_rows_of_a_tuiui_that_stays_away_are_reported_gone(rig, monkeypatch):  # noqa: F811
    from tinyagentos.session_collector import tuiui

    monkeypatch.setattr(tuiui, "FORGET_AFTER", 3.0, raising=False)
    rig.tuiui.say(hello(), app_line(1), READY)
    for run in range(2, 200):
        rig.tuiui.say({"exit": 1}, run=run)
    rig.start()

    async def until(check):  # slower than rig.until: the device list is rate limited
        for _ in range(40):
            if check(got := await rig.rows()):
                return
            await asyncio.sleep(0.5)
        raise AssertionError(got)

    await until(lambda r: len(r) == 1)
    rig.tuiui.say({"exit": 1})
    await until(lambda r: r and r[0]["state"] == "unknown")  # first only unknown
    await until(lambda r: r == [])
    assert any(body.get("gone") for body in rig.sent)


def test_rows_are_given_up_after_ten_minutes():
    from tinyagentos.session_collector import tuiui

    assert tuiui.FORGET_AFTER == 600
