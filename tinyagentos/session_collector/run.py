"""Sends what the instances see: the full list first, then changes, and
something at least every ``heartbeat`` seconds."""
from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable

import httpx

from tinyagentos.session_collector.limits_send import Limits
from tinyagentos.session_collector.pinning import MISMATCH
from tinyagentos.session_collector.tuiui import Instance

logger = logging.getLogger(__name__)

SYNC_PATH = "/api/coding-sessions/collector/sync"
_REVOKED_TRIES = 10  # a revoked credential is retried this many times less often


class Collector:
    """``http`` carries the credential; ``address``, when given, says where
    the controller is now, and ``accepts`` whether a changed address is it."""

    def __init__(self, http: httpx.AsyncClient, *, tuiui: str = "tuiui",
                 instances: list[str | None] | None = None, home: str | None = None,
                 heartbeat: float = 20.0, min_gap: float = 1.0, retry_after: float = 30.0,
                 restart_after: float = 1.0, silence: float = 60.0,
                 address: Callable[[], str | None] | None = None,
                 accepts: Callable[[str], Awaitable[bool]] | None = None,
                 limits: Limits | None = None):  # None: no status line is touched
        self.http = http
        self.limits = limits
        self.address = address
        self.accepts = accepts
        self._url: str | None = None
        self._declined: str | None = None
        self.heartbeat = heartbeat
        self.min_gap = min_gap
        self.retry_after = retry_after
        self._news = asyncio.Event()
        self._fresh = asyncio.Event()  # a new credential: a back-off ends
        self.instances = [
            Instance(d, tuiui=tuiui, home=home or os.environ.get("HOME"), retry_after=retry_after,
                     restart_after=restart_after, silence=silence, changed=self._news.set)
            for d in (instances or [None])
        ]
        self._sent: dict[tuple, dict] | None = None  # None: the next message is full
        self._generations: list[int] = []
        self._credential_no = 0  # counts renewals: an older answer says nothing of limits
        self.activity: dict[tuple, dict] = {}  # by row key, of sessions that work
        self.answers: dict[tuple, list[dict]] = {}  # by row key: which model answered, and when
        self._takes_activity = self._takes_answers = False  # an older controller refuses a field it does not know
        self._loop: asyncio.AbstractEventLoop | None = None

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        watchers = [asyncio.ensure_future(i.watch()) for i in self.instances]
        try:
            while True:
                self._news.clear()
                wait, wake_on_news = await self._send_once()
                if not wake_on_news:  # backing off: changes do not shorten it
                    try:
                        await asyncio.wait_for(self._fresh.wait(), wait)
                    except TimeoutError:
                        pass
                    self._fresh.clear()
                    continue
                await asyncio.sleep(min(self.min_gap, wait))
                try:
                    await asyncio.wait_for(self._news.wait(), max(wait - self.min_gap, 0))
                except TimeoutError:
                    pass
        finally:
            for watcher in watchers:
                watcher.cancel()
            await asyncio.gather(*watchers, return_exceptions=True)

    def _message(self) -> tuple[dict, dict] | None:
        if not all(i.settled for i in self.instances):
            return None
        self.refresh()
        now = {(r["instance"], r["run"], r["id"]): r for i in self.instances for r in i.rows.values()}
        if self._takes_activity:
            for key, doing in self.activity.items():
                if key in now and now[key]["state"] == "working":
                    now[key] = {**now[key], **doing}
        if self._takes_answers:
            for key, answers in self.answers.items():
                if key in now:
                    now[key] = {**now[key], "answers": answers}
        generations = [i.generation for i in self.instances]
        if self._sent is None or generations != self._generations:
            self._generations = generations
            self._sent = None
            body = {"full": True, "sessions": list(now.values())}
        else:
            body = {
                "full": False,
                "sessions": [r for k, r in now.items() if self._sent.get(k) != r],
                "gone": [dict(zip(("instance", "run", "id"), k)) for k in self._sent if k not in now],
            }
        if self.limits is not None:
            self.limits.put(body)
        return body, now

    @property
    def connected(self) -> bool:
        """The controller took the last message, so it is known and the right one."""
        return self._sent is not None

    def refresh(self) -> None:
        """The state of agy rows, looked up anew. From any thread."""
        for i in self.instances:
            try:
                i.refresh()
            except Exception as exc:  # the list goes on without it
                logger.warning("the state of Antigravity sessions could not be read (%s)", type(exc).__name__)

    def working(self, tool: str) -> list[tuple[tuple, str]]:
        """(row key, the tool's own session id) of its sessions that work now."""
        self.refresh()
        return [((r["instance"], r["run"], r["id"]), session)
                for i in self.instances for r in list(i.rows.values())
                if r["tool"] == tool and r["state"] == "working" and (session := i.session(r["id"]))]

    def listed(self, tool: str) -> set[str]:
        """The tool's own ids of all its sessions in the list, at rest or not."""
        self.refresh()
        return {session for i in self.instances for r in list(i.rows.values())
                if r["tool"] == tool and (session := i.session(r["id"]))}

    def set_activity(self, found: dict[tuple, dict]) -> None:
        """From any thread."""
        if found != self.activity:
            self.activity = found
            if self._loop is not None:
                self._loop.call_soon_threadsafe(self._news.set)

    def set_answers(self, found: dict[tuple, list[dict]]) -> None:
        """From any thread."""
        if found != self.answers:
            self.answers = found
            if self._loop is not None:
                self._loop.call_soon_threadsafe(self._news.set)

    def session_of(self, instance: object, run: object, app: object) -> tuple[str | None, str | None]:
        """The tool and its own session id, of an app that is in the list now."""
        for i in self.instances:
            row = i.rows.get(app) if isinstance(app, str) else None
            if row is not None and (row["instance"], row["run"]) == (instance, run):
                return row["tool"], i.session(app)
        return None, None

    def renewed(self, http: httpx.AsyncClient | None = None) -> None:
        """The credential changed. The watchers and their rows stay; *http* is
        a new client, for a changed certificate."""
        if http is not None:
            if self._url is not None:
                http.base_url = self._url
            self.http = http
        self._sent = None
        self._credential_no += 1
        if self.limits is not None:
            self.limits.forget()  # this credential has not been asked yet
        self._fresh.set()
        self._news.set()

    async def _move_to(self, url: str) -> None:
        """Take a changed address, unless it is shown not to be our controller."""
        if url == self._url:
            self._declined = None
            return
        if self._url is not None and self.accepts is not None and not await self.accepts(url):
            if url != self._declined:
                self._declined = url
                logger.warning("the new address does not show the pinned certificate or is "
                               "not reached; still using the last one")
            return
        self._url = self.http.base_url = url
        self._declined = None
        self._sent = None  # a controller new to us has no list to add to
        self._takes_activity = self._takes_answers = False
        if self.limits is not None:
            self.limits.forget()

    async def _send_once(self) -> tuple[float, bool]:
        """Send if there is anything to say. Returns the longest wait until the
        next look, and whether a change may cut it short."""
        if self.address is not None:
            url = self.address()
            if url is None:
                return self.retry_after, False
            await self._move_to(url)
        built = self._message()
        if built is None:
            return self.min_gap, True
        body, now = built
        asked_as = self._credential_no
        try:
            response = await self.http.post(SYNC_PATH, json=body, follow_redirects=False)
        except httpx.HTTPError as exc:
            self._sent = None
            if self.limits is not None:
                self.limits.forget()
            if MISMATCH in str(exc):
                logger.warning("%s; nothing was sent", MISMATCH)
            elif "CERTIFICATE_VERIFY_FAILED" in str(exc):
                logger.warning("the controller's certificate is not trusted and no fingerprint "
                               "is pinned in the credential file; nothing was sent")
            else:
                logger.warning("controller not reached (%s)", type(exc).__name__)
            return self.retry_after, False
        status = response.status_code
        if status == 200:
            self._sent = now
            try:
                names = response.json().get("takes", ())
                takes, answers = "activity" in names, "answers" in names
            except (ValueError, AttributeError, TypeError):
                names, takes, answers = None, False, False
            if (self.limits is not None and asked_as == self._credential_no
                    and await self.limits.answered(body, names)):
                self._news.set()
            if (takes, answers) != (self._takes_activity, self._takes_answers):
                self._takes_activity, self._takes_answers = takes, answers
                if self.activity or self.answers:
                    self._news.set()
            return self.heartbeat, True
        # Whatever was wrong, the next accepted message has to be a full list.
        self._sent = None
        self._takes_activity = self._takes_answers = False  # asked anew: it may be another version now
        if status in (400, 422) and "limits" in body:
            if asked_as == self._credential_no:
                self.limits.refused()
            return await self._send_once()  # once more without: it may be a controller set back
        if self.limits is not None:
            self.limits.forget()
        if status == 409:
            return self.min_gap, True
        if status == 401:
            logger.error("the collector credential is unknown or revoked")
            return self.retry_after * _REVOKED_TRIES, False
        if status == 403:
            logger.warning("waiting for this machine to be approved")
        else:
            logger.error("controller refused the list: HTTP %s %s", status, response.text[:200])
        return self.retry_after, False
