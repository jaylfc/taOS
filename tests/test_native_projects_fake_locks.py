"""The Projects fake controller must answer when several routes are asked at the same time.

The member registry answers while it holds its own lock, and the control route reads the stats of every
part. With the locks taken in opposite orders both stood still for good, and every later test with them.
"""
from __future__ import annotations

import http.client
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

FAKE = Path(__file__).resolve().parents[1] / "native/apps/projects/tests/fake_projects_controller.py"
ROUTES = ("/api/agents/registry", "/__fake/projects")
SECONDS = 4.0
SIGNED_IN = {"Authorization": "Bearer local-token-123", "Connection": "close"}  # the fake's own fixed word


@pytest.fixture
def port():
    proc = subprocess.Popen([sys.executable, str(FAKE)], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    try:
        line = proc.stdout.readline()
        assert line.startswith("LISTENING "), line
        yield int(line.split()[1])
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()


def _get(port: int, path: str) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path, headers=SIGNED_IN)
        answer = conn.getresponse()
        answer.read()
        assert answer.status == 200, (path, answer.status)
    finally:
        conn.close()


def test_the_registry_and_the_control_route_answer_at_the_same_time(port):
    end = time.monotonic() + SECONDS
    stuck: list[str] = []
    wrong: list[str] = []
    answered = dict.fromkeys(ROUTES, 0)

    def ask(path: str) -> None:
        while time.monotonic() < end and not stuck and not wrong:
            try:
                _get(port, path)
            except TimeoutError:
                stuck.append(path)
                return
            except (AssertionError, OSError) as e:
                wrong.append(repr(e))
                return
            answered[path] += 1

    threads = [threading.Thread(target=ask, args=(p,)) for p in ROUTES * 3]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not stuck, f"no answer any more from {sorted(set(stuck))} after {answered}"
    assert not wrong, wrong
    assert all(n > 20 for n in answered.values()), answered
