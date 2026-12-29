# SPDX-License-Identifier: AGPL-3.0-or-later
"""The picture program, `taos-saver-host`: where it is, and one running copy of it.

`--open` while the PC is not locked, `--locked` above the lock screen. A running copy is never switched from one to
the other: it is ended and a new one started. The open one takes its own input and leaves with code 0 when the
person is done with it; the locked one takes none. It says on stdout that it drew, at least once a second; three
seconds without a line and it is killed. It dies with this service (PR_SET_PDEATHSIG). It gets the session's
display and folders in its environment and nothing else.
"""
import ctypes
import os
import signal
import subprocess
import time

from .state import log

OPEN, LOCKED = "open", "locked"
ALIVE_SECONDS = 3
END_SECONDS = 0.4            # to leave by itself after SIGTERM, then kill -9: gone within half a second
REAP_SECONDS = 0.1           # after kill -9. A process stuck in the kernel is left to die later: never wait for it
ENVIRONMENT = ("HOME", "PATH", "USER", "LANG", "LC_ALL", "LC_CTYPE", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
               "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_DATA_DIRS", "XDG_SESSION_TYPE",
               "DBUS_SESSION_BUS_ADDRESS")
_PR_SET_PDEATHSIG = 1
_libc = ctypes.CDLL(None, use_errno=True)


def program():
    """The one place the picture program is run from: shell/bin beside the KWin component this package is in
    (/opt/taos/shell/bin), where an update brings it together with its Qt. Never from the home folder, PATH or an
    environment variable. None when it is not installed."""
    here = os.path.dirname(os.path.realpath(__file__))
    path = os.path.normpath(os.path.join(here, "..", "..", "..", "shell", "bin", "taos-saver-host"))
    return path if os.path.isfile(path) and os.access(path, os.X_OK) else None


class Picture:
    def __init__(self, glib, on_ended):
        self.glib = glib
        self.on_ended = on_ended            # callable(view, exit code or None): it ended without being asked to
        self.process = self.view = self.watch = None
        self.heard = 0.0
        self.dying = []                     # killed and not yet gone

    def start(self, view):
        self._reap()
        path = program()
        if self.process or path is None:
            return False
        parent = os.getpid()

        def die_with_parent():
            _libc.prctl(_PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0)
            if os.getppid() != parent:
                os._exit(1)

        env = {k: os.environ[k] for k in ENVIRONMENT if k in os.environ}
        try:
            self.process = subprocess.Popen([path, "--" + view], env=env, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, preexec_fn=die_with_parent)
        except (OSError, subprocess.SubprocessError) as e:
            log("the picture program could not be started: %s" % e)
            return False
        os.set_blocking(self.process.stdout.fileno(), False)
        self.view, self.heard = view, time.monotonic()
        self.watch = self.glib.io_add_watch(self.process.stdout.fileno(), self.glib.IO_IN | self.glib.IO_HUP,
                                            self._output)
        return True

    def _output(self, fd, cond):
        try:
            data = os.read(fd, 65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if b"\n" in data:
            self.heard = time.monotonic()
        if data:
            return True
        self.watch = None                   # it closed its output: it has ended, or it can say nothing more
        try:
            code = self.process.wait(REAP_SECONDS * 2)     # its output closes a moment before it has exited
        except subprocess.TimeoutExpired:
            code = None
        self._ended("closed its output", code)
        return False

    def _reap(self):
        self.dying = [p for p in self.dying if p.poll() is None]

    def check(self):
        """Called while it runs."""
        self._reap()
        if not self.process:
            return
        code = self.process.poll()
        if code is not None:
            self._ended("ended by itself", code)
        elif time.monotonic() - self.heard > ALIVE_SECONDS:
            self._ended("drew nothing for %d seconds" % ALIVE_SECONDS, None)

    def _ended(self, why, code):
        view = self.view
        log("the picture program (--%s) %s (exit code %s)" % (view, why, code))
        if view == OPEN:
            self.on_ended(view, code)       # a lock is asked for first; the window stays up until then
            self._end(gently=False)
        else:
            self._end(gently=False)         # gone before another is started
            self.on_ended(view, code)

    def end(self):
        """Ask it to leave; kill it if it has not after END_SECONDS. It is gone when this returns."""
        if self.process:
            self._end(gently=True)

    def _end(self, gently):
        process, self.process, self.view = self.process, None, None
        if process is None:
            return
        if self.watch:
            self.glib.source_remove(self.watch)
            self.watch = None
        if gently and process.poll() is None:
            process.terminate()
            try:
                process.wait(END_SECONDS)
            except subprocess.TimeoutExpired:
                pass
        if process.poll() is None:
            process.kill()
        try:
            process.wait(REAP_SECONDS)
        except subprocess.TimeoutExpired:
            log("the picture program (process %d) does not die" % process.pid)
            self.dying.append(process)
        process.stdout.close()
