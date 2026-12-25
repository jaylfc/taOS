"""One ``tuiui ps --watch --json`` child per instance, and what it has said."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
import threading

from tinyagentos.session_collector import antigravity_session
from tinyagentos.session_collector.translate import wire_row

logger = logging.getLogger(__name__)

_LINE_LIMIT = 4 * 1024 * 1024
_EXIT_SERVER_GONE = 5
_EXIT_USAGE = 2
FORGET_AFTER = 600.0  # seconds without a usable list, then the rows are given up


class Instance:
    """``directory`` None is the default instance. ``rows`` are wire rows by
    app id. ``settled`` is False until a first listing has ended. A later
    listing is gathered aside, so ``rows`` is always the last whole list."""

    def __init__(self, directory: str | None, *, tuiui: str, home: str | None,
                 retry_after: float, restart_after: float, silence: float, changed):
        self.directory = directory
        self.tuiui = tuiui
        self.home = home
        self.retry_after = retry_after
        self.restart_after = restart_after
        self.silence = silence  # tuiui pings after 20 s without another line
        self.changed = changed
        self.dropped = 0  # lines that could not be read
        self._usable = 0.0  # when the list was last known to be right
        self._ready = False  # the present child has finished a listing
        self.rows: dict[str, dict] = {}
        self.settled = False
        self.generation = 0  # one per hello: the sender then sends a full list
        self._name = self._run = ""
        self._pending: dict[str, dict] = {}
        self._sessions: dict[str, str] = {}  # the tool's own ids; they never leave this machine
        self._agy: dict[str, int] = {}  # app -> the process of agy, whose lock names its conversation
        self._told: dict[str, tuple[str, str | None]] = {}  # app -> the state tuiui gave an agy row
        self._listing = False
        self._one_at_a_time = threading.Lock()  # refresh() comes from other threads too

    def session(self, app: str) -> str | None:
        row = self.rows.get(app)
        if row is None or row["run"] != self._run:
            return None
        if row["tool"] == antigravity_session.TOOL:
            try:  # looked up every time: the conversation can change while agy runs
                return antigravity_session.conversation_id(self._agy.get(app), self.home)
            except Exception:  # one odd session must not stop the others
                return None
        return self._sessions.get(app)

    def refresh(self) -> bool:
        """Give agy rows their state from the transcript while tuiui says unknown.
        True: a row changed."""
        changed = False
        if self._listing:  # what is known now belongs to the list that is still coming
            return False
        rows = self.rows
        for app, row in list(rows.items()):
            if row["tool"] != antigravity_session.TOOL or row["run"] != self._run:
                continue
            told = self._told.get(app, ("unknown", None))
            if told[0] != "unknown":
                state = told
            else:
                try:
                    state = antigravity_session.state_of_session(self.session(app), self.home)
                except Exception:  # one odd session must not stop the others
                    state = ("unknown", None)
            if (row["state"], row["state_since"]) != state:
                with self._one_at_a_time:
                    # not ended or told anew, and no other list begun, while the file was read
                    if not self._listing and self.rows is rows and rows.get(app) is row:
                        rows[app] = {**row, "state": state[0], "state_since": state[1]}
                        changed = True
        return changed

    async def watch(self) -> None:
        while True:
            try:
                code = await self._one_run()
            except OSError as exc:
                logger.warning("cannot run tuiui: %s", exc)
                code = None
            except Exception as exc:  # the watcher must outlive any fault
                logger.warning("watching tuiui failed (%s), starting again", type(exc).__name__)
                code = None
            self._listing = False
            self.settled = True
            gone_long = asyncio.get_running_loop().time() - self._usable > FORGET_AFTER
            if code == _EXIT_SERVER_GONE or gone_long:
                self.rows = {}  # ended with the app server, or unheard of for too long
            else:
                # Not known to have ended: keep the rows, claim nothing.
                self.rows = {
                    k: {**r, "state": "unknown", "state_since": None} for k, r in self.rows.items()
                }
                self._told = dict.fromkeys(self._told, ("unknown", None))  # tuiui vouches for nothing now
                if code == _EXIT_USAGE:
                    logger.error("this tuiui has no `ps --watch --json`; update it")
            self.changed()
            await asyncio.sleep(
                self.restart_after if code == _EXIT_SERVER_GONE else self.retry_after)

    async def _one_run(self) -> int | None:
        """Read one child to its end. None: we ended it, nothing usable came."""
        where = ["--instance", self.directory] if self.directory else []
        child = await asyncio.create_subprocess_exec(
            self.tuiui, *where, "ps", "--watch", "--json",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            limit=_LINE_LIMIT,
        )
        clock = asyncio.get_running_loop().time
        self._ready, last = False, clock()
        try:
            while True:
                try:
                    # Checked here too: buffered lines are read without waiting.
                    if (left := last + self.silence - clock()) <= 0:
                        raise TimeoutError
                    line = await asyncio.wait_for(child.stdout.readline(), left)
                except TimeoutError:
                    logger.warning("tuiui said nothing usable for %.0f s, starting again",
                                   self.silence)
                    return None
                except ValueError:
                    logger.warning("tuiui sent an over-long line, starting again")
                    return None
                if not line:
                    return await asyncio.wait_for(child.wait(), min(5.0, self.silence))
                # Until `ready`, the listing as a whole has ``silence`` to finish.
                if self._take(line) and self._ready:
                    last = self._usable = clock()
        finally:
            if child.returncode is None:
                child.terminate()  # our own reader, never the app server
                try:
                    await asyncio.wait_for(child.wait(), 5)
                except TimeoutError:
                    child.kill()

    def _take(self, line: bytes) -> bool:
        """False: the line could not be read. It is dropped and counted."""
        try:
            msg = json.loads(line)
            with self._one_at_a_time:
                self._event(msg)
        except Exception:  # whatever one line holds, the list goes on
            self.dropped += 1
            if self.dropped.bit_count() == 1:  # 1, 2, 4, 8 ... so the log stays small
                logger.warning("dropped a line from tuiui that could not be read (%d so far)",
                               self.dropped)
            return False
        return True

    def _event(self, msg: dict) -> None:
        event = msg["event"]
        if not isinstance(event, str):
            raise TypeError("event")
        if event == "hello":
            server = msg.get("server")
            server = server if isinstance(server, dict) else {}
            # The path itself names the user: send a digest of it.
            path = str(msg.get("instance")).encode(errors="surrogatepass")
            self._name = hashlib.sha256(path).hexdigest()[:16]
            pid, started = server.get("pid"), server.get("started")
            self._run = (f"{pid}.{started}" if type(pid) is int and type(started) is int
                         else secrets.token_hex(8))
            self._pending, self._listing, self._sessions = {}, True, {}
            self._agy, self._told = {}, {}
            self._ready = False
        elif event == "app":
            app = msg["app"]
            key = str(app.get("id"))
            told = app.get("claude")
            session = told.get("session_id") if isinstance(told, dict) else None
            if isinstance(session, str) and app.get("alive") is True:
                self._sessions[key] = session
            else:
                self._sessions.pop(key, None)
            row = wire_row(app, self._name, self._run, home=self.home)
            target = self._pending if self._listing else self.rows
            if row is None and app.get("tool") and app.get("alive") is True \
                    and app.get("state") != "exited":
                if self._listing and (held := self.rows.get(key)) and held["run"] == self._run:
                    self._pending[key] = {**held, "state": "unknown", "state_since": None}
                    self._told[key] = ("unknown", None)
                raise ValueError("app row")  # unreadable, which is not an ending
            if row is None:
                target.pop(key, None)
                self._agy.pop(key, None)
                self._told.pop(key, None)
            else:
                target[key] = row
                if row["tool"] == antigravity_session.TOOL:
                    pid = app.get("tool_pid") if type(app.get("tool_pid")) is int else app.get("pid")
                    if type(pid) is int:
                        self._agy[key] = pid
                    else:
                        self._agy.pop(key, None)
                    self._told[key] = (row["state"], row["state_since"])
            if not self._listing:
                self.changed()
        elif event == "gone":
            self._sessions.pop(str(msg.get("id")), None)
            self._agy.pop(str(msg.get("id")), None)
            self._told.pop(str(msg.get("id")), None)
            target = self._pending if self._listing else self.rows
            if target.pop(str(msg.get("id")), None) is not None and not self._listing:
                self.changed()
        elif event == "ready":
            if self._listing:
                self.rows, self._pending, self._listing = self._pending, {}, False
                self.settled = self._ready = True
                self.generation += 1
                self.changed()
        elif event != "ping":
            raise ValueError("event")  # says nothing about the list
