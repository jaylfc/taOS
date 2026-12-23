"""What one tuiui child's lines may and may not change."""
from __future__ import annotations

import asyncio
import json
import os
import signal

import pytest

from tinyagentos.session_collector.tuiui import Instance

from .conftest import READY, app_line, hello


def _instance(tuiui="tuiui", silence=5.0):
    return Instance(None, tuiui=str(tuiui), home=None, retry_after=1, restart_after=1,
                    silence=silence, changed=lambda: None)


def _listed():
    inst = _instance()
    for msg in (hello(), app_line(1), READY):
        assert inst._take(json.dumps(msg).encode())
    return inst


def test_an_unknown_event_does_not_count_as_news():
    inst = _listed()
    assert not inst._take(b'{"event": "unexpected"}')
    assert inst._take(b'{"event": "ping"}') and inst._take(b'{"event": "ready"}')


def test_an_unreadable_row_is_not_an_ending():
    inst = _listed()
    assert not inst._take(json.dumps(app_line(1, tool="Not A Tool")).encode())
    assert len(inst.rows) == 1 and inst.dropped == 1
    assert inst._take(json.dumps(app_line(1, state="exited")).encode()) and inst.rows == {}


@pytest.mark.asyncio
async def test_a_child_that_closes_its_output_and_stays_is_ended(tmp_path):
    stays = tmp_path / "tuiui"
    pidfile = tmp_path / "pid"
    stays.write_text(f"#!/bin/sh\necho $$ > {pidfile}\nexec sleep 40 >&-\n")
    stays.chmod(0o755)
    run = asyncio.ensure_future(_instance(stays, silence=0.5)._one_run())
    done, _ = await asyncio.wait({run}, timeout=10)
    run.cancel()
    await asyncio.gather(run, return_exceptions=True)
    pid = int(pidfile.read_text())
    try:
        assert done, "still waiting for the child to end"
        for _ in range(100):
            if not _alive(pid):
                break
            await asyncio.sleep(0.05)
        assert not _alive(pid), "the child is still running"
    finally:
        if _alive(pid):
            os.kill(pid, signal.SIGKILL)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_listing_keeps_a_session_it_cannot_read_as_unknown():
    inst = _listed()
    assert inst._take(json.dumps(hello()).encode())
    assert not inst._take(json.dumps(app_line(1, tool="Not A Tool")).encode())
    assert inst._take(json.dumps(READY).encode())
    assert [r["state"] for r in inst.rows.values()] == ["unknown"]


def test_one_instance_listing_again_does_not_hold_back_the_others():
    from tinyagentos.session_collector.run import Collector

    collector = Collector(None, instances=["/run/a", "/run/b"])
    for inst in collector.instances:
        for msg in (hello(instance=inst.directory), app_line(1), READY):
            assert inst._take(json.dumps(msg).encode())
    collector.instances[0]._take(json.dumps(hello(instance="/run/a")).encode())
    built = collector._message()
    assert built is not None and len(built[0]["sessions"]) == 2
