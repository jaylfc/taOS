# SPDX-License-Identifier: AGPL-3.0-or-later
"""The lock that was promised when the screensaver start passed. It holds until the screen is seen locked.

KWin's idle timers count from the moment they are armed, so anything that arms them again (an inhibit that ends,
mains or battery, a restart) would push the lock back. This keeps the moment and the lock time on CLOCK_BOOTTIME,
which also counts sleep, in a private file in the runtime folder. Only real input clears it, and only before
the lock is due. While the open screensaver picture is up, input moves it instead: the lock then follows the last
input by the password time alone, the screensaver start having passed already. When in doubt it locks: a file that is broken, not ours or unreadable means the lock is due.
A file from an earlier boot does not count.
"""
import json
import math
import os
import stat
import time

from . import state

RETRY_SECONDS = 5


def boottime():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def path():
    return os.path.join(os.path.dirname(state.path()), "lock-due.json")


def _read():
    """(last input, due, moved) as kept, None for no lock kept, or ValueError for anything that cannot be trusted."""
    try:
        fd = os.open(path(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise ValueError(e)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("not a private file of ours")
        with os.fdopen(fd, "rb", closefd=False) as f:
            obj = json.loads(f.read(4096).decode("utf-8"))
        if obj["boot_id"] != boot_id():
            if not isinstance(obj["boot_id"], str) or not boot_id():
                raise ValueError("no boot id")
            return None
        last, due, moved = float(obj["last"]), float(obj["due"]), bool(obj.get("moved"))
    except (OSError, KeyError, TypeError, OverflowError, RecursionError) as e:
        raise ValueError(e)
    finally:
        os.close(fd)
    if not (math.isfinite(last) and math.isfinite(due)):
        raise ValueError("not a time")
    return last, due, moved


def _write(obj):
    folder = os.path.dirname(path())
    os.makedirs(folder, mode=0o700, exist_ok=True)
    tmp = "%s.%d.tmp" % (path(), os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(fd, 0o600)
            json.dump(obj, f)
            f.flush()
            os.fsync(fd)
        os.replace(tmp, path())
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise


def _remove():
    try:
        os.unlink(path())
    except FileNotFoundError:
        pass
    except OSError as e:        # a folder in its place, say: it reads as broken again, which locks
        state.log("could not remove %s: %s" % (path(), e))


class Keeper:
    def __init__(self, lock, query, clock=boottime, on_change=None):
        self.lock = lock                # ask for the lock
        self.query = query              # ask whether the screen is locked; the answer arrives through seen()
        self.clock = clock
        self.on_change = on_change
        self.due = self.last = None     # due is None: no lock is kept
        self.after_show = False         # True: `due` counts from input under the open picture, without the start time
        self.asked = 0                  # how often the lock has been asked for and not yet seen
        self.asked_at = 0.0

    def _changed(self):
        if self.on_change:
            self.on_change()

    def _save(self):
        try:
            kept = {"boot_id": boot_id(), "last": self.last, "due": self.due}
            if self.after_show:
                kept["moved"] = True
            _write(kept)
            return True
        except OSError as e:
            state.log("the lock time could not be saved (%s); locking now" % e)
            return False

    def _clear(self):
        self.due = self.last = None
        self.after_show = False
        self.asked = 0
        _remove()
        self._changed()

    def load(self, password):
        """What an earlier run of the service left. `password` False: the person wants no password."""
        try:
            kept = _read()
        except ValueError as e:
            state.log("%s cannot be trusted (%s)" % (path(), e))
            if password:
                self.last = self.due = self.clock()
                self._save()
            else:
                _remove()
        else:
            if kept is None:
                _remove()
            else:
                self.last, self.due, self.after_show = kept
        self._changed()

    def passed(self, saver_ms, lock_ms):
        """The screensaver start has passed: keep the lock that now follows from it."""
        if lock_ms is None or self.due is not None:
            return
        self.last = self.clock() - saver_ms / 1000.0
        self.due = self.last + lock_ms / 1000.0
        self.after_show = False
        if not self._save():
            self.ask()
        self._changed()

    def tighten(self, lock_ms, saver_ms=None):
        """The plan changed. It may move a kept lock earlier at once, never later."""
        if self.due is None or lock_ms is None or self.asked:
            return
        due = self.last + (lock_ms - ((saver_ms or 0) if self.after_show else 0)) / 1000.0
        if due < self.due:
            self.due = due
            self._save()
            self.tick()
            self._changed()

    def input(self):
        """Real input. It takes back a lock that is not yet due, never one that is."""
        if self.due is None or self.asked:
            return
        if self.clock() >= self.due:
            self.ask()
        else:
            self._clear()

    def moved(self, delay, ago=0.0):
        """Real input, `ago` seconds old, with the open picture up: the lock now follows it by `delay` seconds
        (None: the plan has no lock, so it is input like any other). One that is due or asked for stays."""
        if delay is None:
            self.input()
            return
        if self.due is None or self.asked:
            return
        now = self.clock()
        if now >= self.due:
            self.ask()
            return
        self.last = now - ago
        self.due, self.after_show = self.last + delay, True
        if not self._save():
            self.ask()
        self._changed()

    def requested(self):
        """Somebody else is asking for the lock right now: see that it happens."""
        now = self.clock()
        if self.due is None or self.due > now:
            self.due = now
            self.last = now if self.last is None else self.last
            self._save()
        self.asked, self.asked_at = self.asked + 1, now
        self._changed()

    def ask(self):
        self.lock()             # first: nothing that only keeps the books may stand before the lock
        self.requested()
        self.query()

    def tick(self):
        """Once a second while a lock is kept."""
        if self.due is None:
            return
        now = self.clock()
        if (not self.asked and now >= self.due) or (self.asked and now - self.asked_at >= RETRY_SECONDS):
            self.ask()
        else:
            self.query()

    def seen(self, locked):
        if locked and self.due is not None:
            self._clear()

    def status(self):
        due_in = None if self.due is None or self.asked else max(0, int(self.due - self.clock()))
        return {"due_in": due_in, "unconfirmed": self.asked}
