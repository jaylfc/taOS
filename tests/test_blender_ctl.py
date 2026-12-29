"""blender-ctl: run the real script as a subprocess with a stand-in blender and bwrap."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "tinyagentos" / "engine_ctl" / "blender_ctl.py"
TOKEN = "tok-blender-test"
JOB = "0123456789ab"

# Stands in for blender: records its argv, writes the asked frames, then does what MODE says.
FAKE_BLENDER = """#!{python}
import json, os, sys, time
args = sys.argv[1:]
mine = args[args.index('--') + 1:]
get = lambda k: mine[mine.index(k) + 1]
open(os.path.join(get('--job'), 'argv.json'), 'w').write(json.dumps(args))
scene = open(os.path.join(get('--job'), 'scene.blend'), 'rb').read()
if b'CRASH' in scene:
    os.kill(os.getpid(), 11)
asked = get('--frames') if '--frames' in mine else sys.stdin.read()
asked = asked.split(',')
if len(asked) > 100:  # a long film: say how many arrived and write the first only
    open(os.path.join(get('--job'), 'count'), 'w').write('%d %s %s' % (len(asked), asked[0], asked[-1]))
    asked = asked[:1]
for n in asked:
    if b'SLOW' in scene:
        time.sleep(60)
    open(os.path.join(get('--job'), 'out', 'frame_%04d.png' % int(n)), 'wb').write(b'px %s' % n.encode())
"""
# Stands in for bwrap: records its own argv, then runs what follows "--".
FAKE_BWRAP = """#!{python}
import json, os, sys
i = sys.argv.index('--')
open({log!r}, 'w').write(json.dumps(sys.argv[1:i]))
os.execv(sys.argv[i + 1], sys.argv[i + 1:])
"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _req(port, method, path, body=None, token=TOKEN, raw=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            out = resp.read()
            if resp.headers.get("Content-Type") == "application/json":
                return resp.status, json.loads(out)
            return resp.status, out
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


@pytest.fixture
def ctl(tmp_path):
    procs = []

    def make(*, bwrap=True, extra=(), mode=0o600):
        tok = tmp_path / "ctl.token"
        tok.write_text(TOKEN + "\n")
        tok.chmod(mode)
        blender = tmp_path / "app" / "blender"  # a folder of its own: the job may read all of it
        blender.parent.mkdir(exist_ok=True)
        blender.write_text(FAKE_BLENDER.format(python=sys.executable))
        blender.chmod(0o755)
        wrap = tmp_path / "bwrap"
        if bwrap:
            wrap.write_text(FAKE_BWRAP.format(python=sys.executable, log=str(tmp_path / "bwrap.json")))
            wrap.chmod(0o755)
        port = _port()
        p = subprocess.Popen([sys.executable, str(SCRIPT), "--blender", str(blender), "--bwrap", str(wrap),
                              "--jobs-dir", str(tmp_path / "jobs"), "--listen-port", str(port),
                              "--token-file", str(tok), *extra], stderr=subprocess.PIPE, start_new_session=True)
        procs.append(p)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                return port
            except OSError:
                if p.poll() is not None:
                    break
                time.sleep(0.05)
        raise AssertionError(f"blender-ctl did not start: {p.stderr.read().decode()}")

    yield make
    for p in procs:
        p.terminate()
        p.wait(timeout=20)


def _start(port, *, job=JOB, holder=JOB, scene=b"BLENDER ok", stop_after_s=60, skip=()):
    assert _req(port, "PUT", f"/jobs/{job}/scene", raw=scene)[0] == 200
    return _req(port, "POST", f"/jobs/{job}/start",
                {"holder": holder, "first": 1, "last": 3, "skip": list(skip), "width": 64, "height": 64,
                 "samples": 4, "format": "png", "stop_after_s": stop_after_s})


def _until(port, states, job=JOB):
    for _ in range(200):
        status, body = _req(port, "GET", f"/jobs/{job}")
        if body.get("state") in states:
            return body
        time.sleep(0.05)
    raise AssertionError(body)


def test_without_bwrap_nothing_is_run(ctl, tmp_path):
    port = ctl(bwrap=False)
    status, body = _req(port, "GET", "/engine/ready")
    assert status == 503 and "bwrap" in body["reason"]
    status, body = _start(port)
    assert status == 503 and "bwrap" in body["error"], body
    time.sleep(0.3)
    assert not (tmp_path / "jobs" / JOB / "argv.json").exists(), "blender ran without a sandbox"
    assert _req(port, "GET", "/engine/status")[1]["state"] == "unloaded"


def test_bwrap_that_disappears_later_still_stops_the_job(ctl, tmp_path):
    port = ctl()
    (tmp_path / "bwrap").unlink()
    status, body = _start(port)
    assert status == 503 and "bwrap" in body["error"], body
    assert not (tmp_path / "jobs" / JOB / "argv.json").exists()


def test_a_render_runs_inside_the_sandbox_with_file_scripts_off(ctl, tmp_path):
    port = ctl()
    assert _req(port, "GET", "/engine/ready")[0] == 200
    assert _start(port, skip=[2])[0] == 200
    body = _until(port, ("done", "failed"))
    assert body["state"] == "done" and body["frames"] == [1, 3], body
    assert _req(port, "GET", f"/jobs/{JOB}/frames/3") == (200, b"px 3")

    box = json.loads((tmp_path / "bwrap.json").read_text())
    job_dir = str(tmp_path / "jobs" / JOB)
    for flag in ("--unshare-all", "--die-with-parent", "--clearenv", "--new-session"):
        assert flag in box, box
    assert "--share-net" not in box
    writable = [box[i + 1] for i, a in enumerate(box) if a == "--bind"]
    assert writable == [job_dir], writable  # one writable folder: the job's own
    assert not any(box[i + 1] in ("/", "/home", "/root", str(tmp_path)) for i, a in enumerate(box)
                   if a in ("--bind", "--ro-bind", "--ro-bind-try"))
    assert str(tmp_path / "ctl.token") not in box

    argv = json.loads((tmp_path / "jobs" / JOB / "argv.json").read_text())
    scene = argv.index(os.path.join(job_dir, "scene.blend"))
    for flag in ("--background", "--disable-autoexec", "--offline-mode", "--factory-startup"):
        assert argv.index(flag) < scene, argv  # before the file is opened
    assert "--enable-autoexec" not in argv


def test_a_crash_is_a_failed_job_with_the_reason(ctl):
    port = ctl()
    assert _start(port, scene=b"BLENDER CRASH")[0] == 200
    body = _until(port, ("done", "failed"))
    assert body["state"] == "failed" and "signal" in body["error"], body


def test_stop_and_the_end_time_both_end_a_render(ctl):
    port = ctl()
    assert _start(port, scene=b"BLENDER SLOW")[0] == 200
    assert _req(port, "GET", f"/jobs/{JOB}")[1]["state"] == "running"
    assert _req(port, "POST", f"/jobs/{JOB}/stop", {"holder": "someone-else"})[0] == 409
    assert _req(port, "POST", f"/jobs/{JOB}/stop", {"holder": JOB})[0] == 200
    assert _until(port, ("stopped",))["state"] == "stopped"
    # nobody asks: it stops by itself when its time is up
    assert _start(port, scene=b"BLENDER SLOW", stop_after_s=1)[0] == 200
    assert _until(port, ("stopped",))["state"] == "stopped"
    assert _req(port, "GET", "/engine/status")[1]["state"] == "unloaded"


def test_one_job_at_a_time_and_unload_ends_it(ctl):
    port = ctl()
    assert _start(port, scene=b"BLENDER SLOW")[0] == 200
    other = "ba9876543210"
    assert _start(port, job=other, holder=other)[0] == 409
    assert _req(port, "POST", "/engine/unload", {"holder": other})[0] == 409
    assert _req(port, "POST", "/engine/unload", {"holder": JOB})[0] == 200
    assert _req(port, "GET", "/engine/status")[1]["state"] == "unloaded"


def test_scene_size_job_names_and_token(ctl, tmp_path):
    port = ctl(extra=("--max-scene-bytes", "16"))
    assert _req(port, "PUT", f"/jobs/{JOB}/scene", raw=b"BLENDER" + b"0" * 64)[0] == 413
    assert not (tmp_path / "jobs" / JOB / "scene.blend").exists()
    for bad in ("..", "../../etc", "ABC", "a/b"):
        assert _req(port, "PUT", f"/jobs/{bad}/scene", raw=b"x")[0] == 404, bad
    assert _req(port, "GET", "/engine/status", token="wrong")[0] == 401
    assert _req(port, "DELETE", f"/jobs/{JOB}")[0] == 200
    assert not (tmp_path / "jobs" / JOB).exists()


def test_a_link_a_job_left_is_never_followed(ctl, tmp_path):
    port = ctl()
    assert _start(port)[0] == 200
    _until(port, ("done",))
    frame = tmp_path / "jobs" / JOB / "out" / "frame_0001.png"
    frame.unlink()
    frame.symlink_to(tmp_path / "ctl.token")
    assert _req(port, "GET", f"/jobs/{JOB}/frames/1")[0] == 404
    assert 1 not in _req(port, "GET", f"/jobs/{JOB}")[1]["frames"]
    scene = tmp_path / "jobs" / JOB / "scene.blend"
    scene.unlink()
    scene.symlink_to(tmp_path / "ctl.token")
    assert _req(port, "PUT", f"/jobs/{JOB}/scene", raw=b"BLENDER new")[0] == 200
    assert (tmp_path / "ctl.token").read_text().strip() == TOKEN
    assert not scene.is_symlink()


def test_the_token_may_not_lie_where_blender_is(tmp_path):
    tok = tmp_path / "ctl.token"
    tok.write_text(TOKEN)
    tok.chmod(0o600)
    r = subprocess.run([sys.executable, str(SCRIPT), "--blender", str(tmp_path / "blender"), "--jobs-dir",
                        "/nonexistent-jobs", "--token-file", str(tok)], capture_output=True, timeout=20)
    assert r.returncode == 2 and b"folder of its own" in r.stderr


def test_a_token_file_others_can_read_is_refused(ctl):
    with pytest.raises(AssertionError, match="0600"):
        ctl(mode=0o644)


def test_the_render_is_started_by_a_thread_that_outlives_the_request(tmp_path, monkeypatch):
    """bwrap --die-with-parent follows the starting THREAD: started by a request thread, the render dies with it."""
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        import blender_ctl
    finally:
        sys.path.remove(str(SCRIPT.parent))
    for name in ("blender", "bwrap"):
        (tmp_path / name).write_text("#!/bin/sh\n")
        (tmp_path / name).chmod(0o755)
    seen = []

    class Proc:
        pid, returncode = 0, None

        def __init__(self, *args, **kwargs):
            seen.append(threading.current_thread())

        def poll(self):
            return None

    monkeypatch.setattr(blender_ctl.subprocess, "Popen", Proc)
    engine = blender_ctl.Engine(str(tmp_path / "blender"), str(tmp_path / "bwrap"), str(tmp_path / "jobs"), 100)
    os.makedirs(engine.job_dir("a1"))
    (Path(engine.job_dir("a1")) / "scene.blend").write_bytes(b"BLENDER")
    answers = []
    request = threading.Thread(target=lambda: answers.append(engine.start("a1", {
        "holder": "h", "first": 1, "last": 1, "width": 8, "height": 8, "samples": 1, "format": "png",
        "stop_after_s": 60})))
    request.start()
    request.join()
    engine.timer.cancel()
    assert answers[0][0] == 200
    assert seen[0] is not request and seen[0].is_alive()


@pytest.mark.parametrize("skip_every_second", [False, True])
def test_a_film_of_100000_frames_starts(ctl, tmp_path, skip_every_second):
    port = ctl()
    first, last = 1, 100_000
    skip = list(range(first + 1, last + 1, 2)) if skip_every_second else []
    assert _req(port, "PUT", f"/jobs/{JOB}/scene", raw=b"BLENDER ok")[0] == 200
    status, body = _req(port, "POST", f"/jobs/{JOB}/start", {
        "holder": JOB, "first": first, "last": last, "skip": skip, "width": 8, "height": 8, "samples": 1,
        "format": "png", "stop_after_s": 60})
    assert status == 200, body
    assert _until(port, ("done", "failed"))["state"] == "done"
    count = (tmp_path / "jobs" / JOB / "count").read_text().split()
    assert count == ([str(50_000), "1", "99999"] if skip_every_second else [str(100_000), "1", "100000"])


def test_the_longest_skip_list_fits_the_request(ctl):
    """A film resumed with all frames but one done, at the highest frame numbers Blender has."""
    port = ctl()
    last = 1_048_574
    first = last - 99_999
    assert _req(port, "PUT", f"/jobs/{JOB}/scene", raw=b"BLENDER ok")[0] == 200
    status, body = _req(port, "POST", f"/jobs/{JOB}/start", {
        "holder": JOB, "first": first, "last": last, "skip": list(range(first, last)), "width": 8, "height": 8,
        "samples": 1, "format": "png", "stop_after_s": 60})
    assert status == 200, body
    assert _until(port, ("done", "failed"))["frames"] == [last]


def test_stop_answers_while_a_slow_upload_runs_and_rechecks_running_job(ctl, tmp_path):
    """A slow scene upload must not hold the engine lock and block stop(), and must re-check before replacing."""
    import http.client
    port = ctl()
    assert _req(port, "PUT", f"/jobs/{JOB}/scene", raw=b"BLENDER slow")[0] == 200
    assert _req(port, "POST", f"/jobs/{JOB}/start", {
        "holder": JOB, "first": 1, "last": 1, "width": 8, "height": 8, "samples": 1, "format": "png",
        "stop_after_s": 60})[0] == 200

    # Start a slow PUT for another job b2 that sends headers + 1 byte and blocks
    release = threading.Event()
    sent_first = threading.Event()
    upload_status = []

    def slow_put(job_id: str):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.putrequest("PUT", f"/jobs/{job_id}/scene")
        c.putheader("Authorization", f"Bearer {TOKEN}")
        c.putheader("Content-Length", "10")
        c.endheaders()
        c.send(b"BLENDER")
        sent_first.set()
        release.wait(10)
        c.send(b"123")
        r = c.getresponse()
        upload_status.append(r.status)
        r.read()
        c.close()

    t = threading.Thread(target=slow_put, args=("b2",), daemon=True)
    t.start()
    assert sent_first.wait(5)
    t0 = time.monotonic()
    st, _ = _req(port, "POST", f"/jobs/{JOB}/stop", {"holder": JOB})
    elapsed = time.monotonic() - t0
    release.set()
    t.join(5)
    assert st == 200 and elapsed < 2.0, (st, elapsed)
    assert upload_status == [200]

    # Now verify put_scene re-checks self.job == job before replacing scene.blend
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        import blender_ctl
    finally:
        sys.path.remove(str(SCRIPT.parent))
    eng = blender_ctl.Engine(str(tmp_path / "blender"), str(tmp_path / "bwrap"), str(tmp_path / "jobs2"), 100)
    os.makedirs(eng.job_dir("c3"), exist_ok=True)
    scene = Path(eng.job_dir("c3")) / "scene.blend"
    scene.write_bytes(b"BLENDER original")

    class SlowStream:
        def __init__(self):
            self.n = 0

        def read(self, _):
            if self.n == 0:
                self.n = 1
                eng.job = "c3"  # job started while upload was streaming
                return b"BLENDER new!"
            return b""

    code, _ = eng.put_scene("c3", SlowStream(), 12)
    assert code == 409
    assert scene.read_bytes() == b"BLENDER original"


@pytest.mark.parametrize("kind", ["file", "fifo", "link"])
def test_start_replaces_hostile_out_entry(ctl, tmp_path, kind):
    """If a previous run replaced out with a regular file, FIFO, or symlink, start() cleans it safely."""
    port = ctl()
    assert _req(port, "PUT", f"/jobs/{JOB}/scene", raw=b"BLENDER ok")[0] == 200
    out = tmp_path / "jobs" / JOB / "out"
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "keep.txt"
    marker.write_text("safe")
    if kind == "file":
        out.write_text("not a dir")
    elif kind == "fifo":
        os.mkfifo(out)
    else:
        out.symlink_to(outside)
    status, body = _req(port, "POST", f"/jobs/{JOB}/start", {
        "holder": JOB, "first": 1, "last": 1, "width": 8, "height": 8, "samples": 1, "format": "png",
        "stop_after_s": 60})
    assert status == 200, body
    assert _until(port, ("done", "failed"))["state"] == "done"
    assert marker.read_text() == "safe"
