"""Pages of a session's text, asked for by a device and answered by the
collector on the session's machine. Kept in memory only, and only while
somebody waits for them: nothing here is stored or logged.

Parsed as strictly as the sync message. Errors never repeat a value.
"""
from __future__ import annotations

import asyncio
import json
import time
import unicodedata
import uuid
from collections import deque
from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

MAX_ENTRIES = 40
MAX_PAGE_BYTES = 32 * 1024  # the whole page, not only its entries
MAX_TEXT_BYTES = 4 * 1024
MAX_TITLE = 160
MAX_BODY_BYTES = 64 * 1024
ANSWER_S = 2.0  # how long a device waits for its page
HOLD_S = 10.0  # how long a collector's question for work is kept open
GONE_S = 5.0  # without a question for that long nobody is there to answer
MAX_OPEN = 8  # for one collector
MAX_COMMAND = 6 * 1024  # of one step, asked for by a tap
MAX_OUTPUT = 12 * 1024  # of a longer one the beginning and the end
MAX_OUTPUT_END = 8 * 1024

Place = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{1,16}-[0-9]{1,15}$")]
Step = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{1,16}-[0-9]{1,15}\.[0-9]{1,4}$")]
Call = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Asked = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


def clean(text: str, limit: int = MAX_TEXT_BYTES) -> tuple[str, bool]:
    """Without characters that steer a screen; whether something was cut."""
    raw = text.encode("utf-8", "ignore")
    cut = len(raw) > limit
    text = raw[:limit].decode("utf-8", "ignore").replace("\r\n", "\n")
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs")
                   or c == "\u200d"), cut


class InvalidAnswer(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Entry(_Strict):
    id: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,15}\.[0-9]{1,4}$")]
    kind: Literal["user", "agent", "tool", "note"]
    text: str | None = None
    cut: bool = False
    tool: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,64}$")] | None = None
    title: str | None = None
    call: Call | None = None
    ok: bool | None = None
    at: Annotated[str, StringConstraints(pattern=r"^[0-9T:.+-]{19,40}$")] | None = None

    @field_validator("text")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        if v is not None and clean(v) != (v, False):
            raise ValueError("not clean text")
        return v

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        if v is not None and clean(v, MAX_TITLE) != (v, False):
            raise ValueError("not a title")
        return v


class Page(_Strict):
    entries: Annotated[list[Entry], Field(max_length=MAX_ENTRIES)]
    older: Place | None
    newest: Place
    gap: bool
    finished: Annotated[dict[Call, bool], Field(max_length=MAX_ENTRIES)]
    left_out: Annotated[int, Field(ge=0, le=2**53)]


class StepText(_Strict):
    """What one tool call did. ``output`` None: it has not ended."""

    command: str
    command_cut: bool = False
    output: str | None
    output_end: str | None = None
    left_out: Annotated[int, Field(ge=0, le=2**53)] = 0  # bytes between the two
    unread: bool = False  # no result, and not all after the call could be read

    @field_validator("command", "output", "output_end")
    @classmethod
    def _clean(cls, v: str | None, info) -> str | None:
        limit = {"command": MAX_COMMAND, "output": MAX_OUTPUT, "output_end": MAX_OUTPUT_END}[info.field_name]
        if v is not None and clean(v, limit) != (v, False):
            raise ValueError("not clean text")
        return v


class Answer(_Strict):
    ask: Asked
    page: Page | None = None
    step: StepText | None = None
    # moved: the place is not in the file any more. cannot_show: no reader for this tool, or no file.
    # not_shared: this machine keeps commands and output to itself.
    error: Literal["moved", "cannot_show", "not_shared"] | None = None


def parse_answer(body: bytes) -> Answer:
    try:
        data = json.loads(body)
        answer = Answer.model_validate(data)
        if answer.page is not None and len(json.dumps(
                data["page"], ensure_ascii=False, separators=(",", ":")).encode()) > MAX_PAGE_BYTES:
            raise InvalidAnswer
    except (ValidationError, ValueError, RecursionError):
        raise InvalidAnswer from None
    if [answer.page, answer.step, answer.error].count(None) != 2:
        raise InvalidAnswer
    return answer


class NotReachable(Exception):
    """No collector is there that may read text, or it did not answer in time."""


class _Desk:
    """One collector's open asks."""

    def __init__(self) -> None:
        self.asks: deque[tuple[str, dict]] = deque()
        self.open: dict[str, asyncio.Future] = {}
        self.news = asyncio.Event()
        self.turn = 0  # the newest question for work ends the ones before it
        self.held = 0
        self.last = float("-inf")


class PageRelay:
    def __init__(self) -> None:
        self._desks: dict[str, _Desk] = {}

    def _desk(self, collector_id: str) -> _Desk:
        return self._desks.setdefault(collector_id, _Desk())

    async def ask(self, collector_id: str, what: dict, *, within: float | None = None) -> Answer:
        desk = self._desks.get(collector_id)
        if desk is None or len(desk.open) >= MAX_OPEN or (
                not desk.held and time.monotonic() - desk.last > GONE_S):
            raise NotReachable
        ask = uuid.uuid4().hex
        answer = desk.open[ask] = asyncio.get_running_loop().create_future()
        desk.asks.append((ask, what))
        desk.news.set()
        try:
            return await asyncio.wait_for(answer, ANSWER_S if within is None else within)
        except TimeoutError:
            raise NotReachable from None
        finally:
            del desk.open[ask]

    async def next(self, collector_id: str, going: Callable[[], bool] = lambda: True) -> dict | None:
        """The next ask, or None after ``HOLD_S`` without one, or soon after
        *going* says that the server ends: a held request would delay that."""
        now = time.monotonic()
        for key in [k for k, d in self._desks.items() if not d.held and not d.open and now - d.last > 60]:
            del self._desks[key]
        desk = self._desk(collector_id)
        desk.turn += 1
        turn = desk.turn
        desk.news.set()  # wakes an older one, which then leaves
        desk.held += 1
        end = now + HOLD_S
        try:
            while desk.turn == turn and going() and time.monotonic() < end:
                while desk.asks:
                    ask, what = desk.asks.popleft()
                    if ask in desk.open:  # somebody still waits for it
                        return {"ask": ask, **what}
                desk.news.clear()
                try:
                    await asyncio.wait_for(desk.news.wait(), min(1.0, end - time.monotonic()))
                except TimeoutError:
                    pass
            return None
        finally:
            desk.held -= 1
            desk.last = time.monotonic()

    def answer(self, collector_id: str, answer: Answer) -> bool:
        """False: nobody waits for it (any more), or it was another's."""
        desk = self._desks.get(collector_id)
        waiting = desk.open.get(answer.ask) if desk else None
        if waiting is None or waiting.done():
            return False
        waiting.set_result(answer)
        return True


def relay(app_state) -> PageRelay:
    if getattr(app_state, "coding_page_relay", None) is None:
        app_state.coding_page_relay = PageRelay()
    return app_state.coding_page_relay
