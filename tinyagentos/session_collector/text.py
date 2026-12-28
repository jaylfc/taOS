"""Answers for pages of a session's text. Runs only when the person who starts
the collector says so (``--session-text``); on a machine that a person joined, the
controller cannot switch it on. The controller names an app of the list; which
file that is stays here."""
from __future__ import annotations

import asyncio
import logging
import os

import httpx

from tinyagentos.session_collector.activity import READERS
from tinyagentos.session_collector.pinning import MISMATCH
from tinyagentos.session_collector.read_session import CannotRead, Moved, read_page, read_step
from tinyagentos.session_collector.run import _REVOKED_TRIES, Collector

logger = logging.getLogger(__name__)

NEXT_PATH = "/api/coding-sessions/collector/pages/next"
ANSWER_PATH = "/api/coding-sessions/collector/pages/answer"


class TextAnswers:
    def __init__(self, collector: Collector, *, home: str | None = None, steps: bool = False):
        self.collector = collector
        self.steps = steps  # commands and output too, one step at a time (``--session-steps``)
        self.home = home or os.environ.get("HOME") or "/nonexistent"
        self._why: str | None = None  # said last; the same again is no news

    async def run(self) -> None:
        said = None
        while True:
            try:
                wait, said = await self._one(said)
            except httpx.HTTPError as exc:
                wait = self.collector.retry_after
                if MISMATCH in str(exc) and said != MISMATCH:
                    said = MISMATCH
                    logger.warning("%s; no session text was sent", MISMATCH)
            except Exception as exc:  # one odd answer must not end the reading for good
                wait = self.collector.retry_after
                logger.warning("a page could not be answered (%s)", type(exc).__name__)
            if wait:
                await asyncio.sleep(wait)

    async def _one(self, said: object) -> tuple[float, object]:
        """One question for work and its answer. The wait until the next one."""
        if not self.collector.connected:  # the sync finds and proves the controller
            return self.collector.min_gap, said
        http = self.collector.http
        clock = asyncio.get_running_loop().time
        asked = clock()
        response = await http.post(NEXT_PATH, json={}, follow_redirects=False)
        status = response.status_code
        if status != 200:
            if status != said:
                logger.warning("no session text can be asked for: HTTP %s", status)
            return self.collector.retry_after * (_REVOKED_TRIES if status in (401, 404) else 1), status
        ask = response.json()
        if ask.get("ask") is None:
            # Sent away at once: a second collector has the same credential.
            return (0.0 if clock() - asked > self.collector.min_gap else self.collector.min_gap), None
        answer = await asyncio.to_thread(self.answer, ask)
        await http.post(ANSWER_PATH, json={"ask": ask["ask"], **answer}, follow_redirects=False)
        return 0.0, None

    def answer(self, ask: dict) -> dict:
        if ask.get("step") is not None and not self.steps:
            return {"error": "not_shared"}
        try:
            tool, session = self.collector.session_of(ask.get("instance"), ask.get("run"), ask.get("id"))
            reader = READERS.get(tool) if isinstance(tool, str) else None
            if reader is None or session is None:
                raise CannotRead("no reader")
            path = reader.session_file(session, self.home)
            if ask.get("step") is not None:
                return {"step": read_step(path, ask["step"], reader.step, reader.outcome)}
            return {"page": read_page(path, reader.understand,
                                      before=ask.get("before"), after=ask.get("after"))}
        except Moved:
            return {"error": "moved"}
        except (CannotRead, OSError) as exc:
            # The reader's own words never name a path; those of the system do.
            why = str(exc) if isinstance(exc, CannotRead) else type(exc).__name__
            if why != self._why:
                logger.warning("a session cannot be shown: %s", why)
            self._why = why
            return {"error": "cannot_show"}
