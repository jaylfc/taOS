# SPDX-License-Identifier: AGPL-3.0-or-later
"""tsk-rq3vxj: a native fake controller ends when its test ends, also when the test was cut off.

A fake that outlives its test becomes an orphan. The Qt harness ends it in a destructor that
does not run when the test is killed or times out, and a shell script's trap does not run on
SIGKILL, so the process is left running (about 140 of them, ~2 GB, found 31 Dec). The repair is
end_with_parent() in native/testing/fake_controller.py: PR_SET_PDEATHSIG makes the kernel send
the fake a signal when the process that started it dies, and a ppid race check leaves it at once
when the parent was already gone.

    python3 -m pytest native/testing/test_fake_ends_with_parent.py -q

Test 1 is behavioural: start a real fake from a small parent, SIGKILL that parent, and the fake
must be gone within 2 s. It is red before the repair (the fake runs on) and green after.
Test 2 is a static scan: every fake that is started as a process must call end_with_parent(),
either directly or by delegating to fake_controller.main() (which calls it first). The plugin
modules (fake_calendar, fake_memory, fake_providers, fake_transfers and the projects/* route
plugins) are never started as a process, so they are exempt; the scan lists them and why.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent
FAKE_CONTROLLER = HERE / "fake_controller.py"


def _alive(pid):
    return pid is not None and Path("/proc/%d" % pid).exists()


def test_fake_is_gone_when_its_parent_is_killed(tmp_path):
    """A fake started from a parent that is SIGKILLed must be gone within 2 s (tsk-rq3vxj).

    A small parent starts the fake and reports its pid, then waits to be killed. Killing the
    parent the way a cut-off test is killed (SIGKILL, no trap runs) must end the fake through
    PR_SET_PDEATHSIG. The fake calls the SHIPPED end_with_parent(), so this proves the repair,
    not a copy of it. Before the repair the fake runs on and this fails.
    """
    parent = tmp_path / "parent.py"
    parent.write_text(
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, sys.argv[1]],\n"
        "                         stdout=subprocess.DEVNULL, stderr=sys.stderr)\n"
        "sys.stderr.write('CHILD %d\\n' % child.pid)\n"
        "sys.stderr.flush()\n"
        "while True:\n"
        "    time.sleep(0.1)\n"
    )
    # The fake calls the real end_with_parent() from the shipped module, then signals it is
    # ready (a file, so the test can wait for it) and loops.
    ready = tmp_path / "ready"
    fake = tmp_path / "fake_probe.py"
    fake.write_text(
        "import os, sys, time\n"
        "sys.path.insert(0, %r)\n"
        "from fake_controller import end_with_parent\n"
        "end_with_parent()\n"
        "open(%r, 'w').write('ready')\n"
        "sys.stderr.write('CHILD %%d\\n' %% os.getpid())\n"
        "sys.stderr.flush()\n"
        "while True:\n"
        "    time.sleep(0.1)\n" % (str(HERE), str(ready))
    )
    proc = subprocess.Popen(
        [sys.executable, str(parent), str(fake)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )
    fake_pid = None
    deadline = time.time() + 10
    while time.time() < deadline:
        line = proc.stderr.readline()
        if not line:
            break
        if line.startswith("CHILD "):
            fake_pid = int(line.split()[1])
            break
    assert fake_pid is not None, "the fake never reported its pid"
    # Wait until the fake has actually run end_with_parent() (it writes the ready file after),
    # so the kill does not race ahead of the prctl.
    deadline = time.time() + 5
    while time.time() < deadline and not ready.exists():
        time.sleep(0.02)
    assert ready.exists(), "the fake never finished end_with_parent()"
    assert _alive(fake_pid), "the fake is not running before the parent is killed"
    # Cut the parent off the way a killed or timed-out test is cut: SIGKILL, no trap runs.
    proc.kill()
    proc.wait(timeout=5)
    # The fake must be gone within 2 s of the parent's death.
    deadline = time.time() + 2
    while time.time() < deadline:
        if not _alive(fake_pid):
            break
        time.sleep(0.05)
    try:
        assert not _alive(fake_pid), (
            "the fake (pid %d) outlived its parent: PR_SET_PDEATHSIG did not end it" % fake_pid)
    finally:
        # Never leave an orphan behind, even if the assert above fails.
        if _alive(fake_pid):
            try:
                os.kill(fake_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def _runnable_fakes():
    """Every fake_*.py under native/ that is started as a process.

    A fake is runnable when it (or what it imports) starts a server/listener at run time:
    it calls fake_controller.main(), has its own serve loop, or runs one at import time.
    The plugin modules only define handle()/reset() and are imported, never started, so they
    are not in this list.
    """
    out = []
    for p in sorted(NATIVE.rglob("fake_*.py")):
        text = p.read_text()
        runnable = (
            "fc.main()" in text
            or "fake_controller.main" in text
            or "serve_forever" in text
            or "asyncio.run" in text
            or "start_unix_server" in text
            or "GLib.MainLoop" in text
            or "DBusGMainLoop" in text
        )
        if runnable:
            out.append(p)
    return out


def _calls_end_with_parent(p):
    """True when the fake calls end_with_parent() directly or delegates to fake_controller.main()."""
    text = p.read_text()
    if "end_with_parent()" in text:
        return True
    # Delegating to fc.main() covers it: the shared main() calls end_with_parent() first.
    if "fc.main()" in text or "fake_controller.main" in text:
        return True
    return False


def test_every_runnable_fake_ends_with_its_parent():
    """Every fake started as a process calls end_with_parent() (directly or via fc.main())."""
    missing = [str(p.relative_to(NATIVE)) for p in _runnable_fakes() if not _calls_end_with_parent(p)]
    assert not missing, (
        "these runnable fakes do not call end_with_parent(): " + ", ".join(missing))
