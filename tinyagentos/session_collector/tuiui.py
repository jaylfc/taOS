"""One ``tuiui ps --watch --json`` child per instance, and what it has said."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets

from tinyagentos.session_collector.translate import wire_row

logger = logging.getLogger(__name__)

_LINE_LIMIT = 4 * 1024 * 1024
_EXIT_SERVER_GONE = 5
_EXIT_USAGE = 2


class Instance:
    """``directory`` None is the default instance. ``rows`` are wire rows by
    app id. ``settled`` is False between a start and its ``ready``: a half
    listed instance must not be sent, its missing rows would read as ended."""

    def __init__(self, directory: str | None, *, tuiui: str, home: str | None,
                 retry_after: float, restart_after: float, silence: float, changed):
        self.directory = directory
        self.tuiui = tuiui
        self.home = home
        self.retry_after = retry_after
        self.restart_after = restart_after
        self.silence = silence  # tuiui pings after 20 s without another line
        self.changed = changed
        self.rows: dict[str, dict] = {}
        self.settled = False
        self.generation = 0  # one per hello: the sender then sends a full list
        self._name = self._run = ""
        self._pending: dict[str, dict] = {}
        self._listing = False

    async def watch(self) -> None:
        while True:
            try:
                code = await self._one_run()
            except OSError as exc:
                logger.warning("cannot run tuiui: %s", exc)
                code = None
            self._listing = False
            self.settled = True
            if code == _EXIT_SERVER_GONE:
                self.rows = {}  # the app server ended, and every app with it
            else:
                # Not known to have ended: keep the rows, claim nothing.
                self.rows = {
                    k: {**r, "state": "unknown", "state_since": None} for k, r in self.rows.items()
                }
                if code == _EXIT_USAGE:
                    logger.error("this tuiui has no `ps --watch --json`; update it")
            self.changed()
            await asyncio.sleep(
                self.restart_after if code == _EXIT_SERVER_GONE else self.retry_after)

    async def _one_run(self) -> int | None:
        """Read one child to its end. None: we ended it for being silent."""
        where = ["--instance", self.directory] if self.directory else []
        child = await asyncio.create_subprocess_exec(
            self.tuiui, *where, "ps", "--watch", "--json",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            limit=_LINE_LIMIT,
        )
        try:
            while True:
                try:
                    line = await asyncio.wait_for(child.stdout.readline(), self.silence)
                except TimeoutError:
                    logger.warning("tuiui said nothing for %.0f s, starting again", self.silence)
                    return None
                except ValueError:
                    logger.warning("tuiui sent an over-long line, starting again")
                    return None
                if not line:
                    return await child.wait()
                self._take(line)
        finally:
            if child.returncode is None:
                child.terminate()  # our own reader, never the app server
                try:
                    await asyncio.wait_for(child.wait(), 5)
                except TimeoutError:
                    child.kill()

    def _take(self, line: bytes) -> None:
        try:
            msg = json.loads(line)
            event = msg["event"]
        except (ValueError, KeyError, TypeError):
            logger.warning("ignoring a line from tuiui that is not an event")
            return
        if event == "hello":
            server = msg.get("server") or {}
            # The path itself names the user: send a digest of it.
            self._name = hashlib.sha256(str(msg.get("instance")).encode()).hexdigest()[:16]
            pid, started = server.get("pid"), server.get("started")
            self._run = (f"{pid}.{started}" if type(pid) is int and type(started) is int
                         else secrets.token_hex(8))
            self._pending, self._listing, self.settled = {}, True, False
        elif event == "app" and isinstance(msg.get("app"), dict):
            app = msg["app"]
            key = str(app.get("id"))
            row = wire_row(app, self._name, self._run, home=self.home)
            target = self._pending if self._listing else self.rows
            if row is None:
                target.pop(key, None)
            else:
                target[key] = row
            if not self._listing:
                self.changed()
        elif event == "gone":
            target = self._pending if self._listing else self.rows
            if target.pop(str(msg.get("id")), None) is not None and not self._listing:
                self.changed()
        elif event == "ready" and self._listing:
            self.rows, self._pending, self._listing = self._pending, {}, False
            self.settled = True
            self.generation += 1
            self.changed()
