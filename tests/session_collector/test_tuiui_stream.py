"""What one tuiui child's lines may and may not change."""
from __future__ import annotations

import asyncio
import json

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
    stays.write_text("#!/bin/sh\nexec sleep 40 >&-\n")
    stays.chmod(0o755)
    run = asyncio.ensure_future(_instance(stays, silence=0.5)._one_run())
    done, _ = await asyncio.wait({run}, timeout=10)
    run.cancel()
    await asyncio.gather(run, return_exceptions=True)
    assert done, "still waiting for the child to end"
