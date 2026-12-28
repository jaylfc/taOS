"""The collector's sync message, parsed strictly.

Anything that is not on this list is refused, never dropped: that is how a
full path, user name, command line or argument list stays out of taOS. Errors
name the field and never repeat the value. ``limits`` is the exception: what is
wrong in it is dropped, and only known words and numbers are kept.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from tinyagentos.coding_live.ai_limits import read_limits

MAX_BODY_BYTES = 256 * 1024
MAX_SESSIONS = 200
KNOWN_STATES = frozenset({"working", "waiting", "idle", "paused", "unknown"})
#: What a working session does. A fixed list: a word that is not here is dropped.
KNOWN_ACTIVITIES = frozenset({
    "command", "edit", "read", "web", "helper", "tool", "thinking", "compacting"})
_STATE_ALIASES = {"blocked": "waiting"}  # tuiui's word for it
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]-]{0,63}")
_MOST_ANSWERS = 8
_TOOL = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")
_MAX_PROJECT = 100
_MAX_INT = 2**63 - 1
_MOST_DIGITS = 40  # no number we read is anywhere near this long

Token = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:-]{1,64}$")]


class InvalidMessage(ValueError):
    def __init__(self, field: str):
        self.field = field
        super().__init__(field)


class TooManySessions(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Key(_Strict):
    """What names one app on one machine."""

    instance: Token
    run: Token
    id: Token

    @field_validator("id", mode="before")
    @classmethod
    def _number_id(cls, v: Any) -> Any:
        return str(v) if type(v) is int and 0 <= v <= _MAX_INT else v

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.instance, self.run, self.id)


def folder_name(v: str) -> str:
    """*v* when it can be the name of one folder, as a machine reports it."""
    if (
        not v or len(v) > _MAX_PROJECT or not v.isprintable()
        or "/" in v or "\\" in v or v in (".", "..") or v.startswith("~")
    ):
        raise ValueError("not a folder name")
    return v


class Row(Key):
    tool: str
    project: str | None = None
    state: str
    state_since: Any = None
    activity: Any = None
    activity_since: Any = None
    answers: Any = None  # the newest: (model, time), oldest first
    tool_pid: int | None = Field(default=None, ge=0, le=_MAX_INT)
    tool_started: float | None = Field(default=None, ge=0, le=_MAX_INT, allow_inf_nan=False)

    @field_validator("tool")
    @classmethod
    def _tool_name(cls, v: str) -> str:
        if not _TOOL.fullmatch(v):
            raise ValueError("not a tool name")
        return v

    @field_validator("project")
    @classmethod
    def _folder_name_only(cls, v: str | None) -> str | None:
        return None if v is None else folder_name(v)

    @field_validator("state")
    @classmethod
    def _state_word(cls, v: str) -> str:
        v = _STATE_ALIASES.get(v, v)
        return v if v in KNOWN_STATES else "unknown"

    @field_validator("activity")
    @classmethod
    def _activity_word(cls, v: Any) -> str | None:
        return v if isinstance(v, str) and v in KNOWN_ACTIVITIES else None

    @field_validator("answers")
    @classmethod
    def _models(cls, v: Any) -> list[tuple[str, float]]:
        out = []
        for one in v[-_MOST_ANSWERS:] if isinstance(v, list) else []:
            model, at = (one.get("model"), one.get("at")) if isinstance(one, dict) else (None, None)
            if isinstance(model, str) and _MODEL.fullmatch(model) and isinstance(at, str):
                try:
                    out.append((model, cls._utc_time(at)))
                except ValueError:
                    continue
        return sorted(out, key=lambda a: a[1])

    @field_validator("state_since", "activity_since")
    @classmethod
    def _utc_time(cls, v: Any) -> float | None:
        """ISO 8601 with a zone -> epoch seconds. ``0`` means not known. Any
        other number is refused: milliseconds must not pass for seconds."""
        if v is None or (type(v) in (int, float) and v == 0):
            return None
        if isinstance(v, str) and len(v) <= 40:
            try:
                when = datetime.fromisoformat(v)
                if when.tzinfo is not None and (stamp := when.timestamp()) >= 0:
                    return stamp
            except (ValueError, OverflowError):
                pass
        raise ValueError("not a UTC time")


class Message(_Strict):
    full: bool
    sessions: list[Row]
    gone: list[Key] = []
    #: Checked entry by entry: a typed list would refuse the whole message.
    limits: Any = None

    @field_validator("limits")
    @classmethod
    def _limits(cls, v: Any) -> list | None:
        return read_limits(v)


#: Stands for an integer too long to read. It is no number, so a strict field
#: refuses it and ``limits`` leaves that one entry out.
_TOO_LONG = object()


def _integer(digits: str) -> Any:
    """Python refuses to convert thousands of digits, which would otherwise
    refuse the whole message for one bad number."""
    return int(digits) if len(digits) <= _MOST_DIGITS else _TOO_LONG


def parse(body: bytes) -> Message:
    try:
        data = json.loads(body, parse_int=_integer)
    except (ValueError, RecursionError):
        raise InvalidMessage("body") from None
    if not isinstance(data, dict):
        raise InvalidMessage("body")
    for name in ("sessions", "gone"):
        if isinstance(data.get(name), list) and len(data[name]) > MAX_SESSIONS:
            raise TooManySessions
    try:
        message = Message.model_validate(data)
    except ValidationError as exc:
        first = exc.errors(include_input=False, include_url=False)[0]
        if first["type"] == "extra_forbidden":
            raise InvalidMessage("unknown field") from None
        raise InvalidMessage(".".join(str(p) for p in first["loc"])) from None
    if message.full and message.gone:
        raise InvalidMessage("gone")
    if len({r.key for r in message.sessions}) != len(message.sessions):
        raise InvalidMessage("sessions: the same app twice")
    if len({r.instance for r in message.sessions}) != len({(r.instance, r.run) for r in message.sessions}):
        raise InvalidMessage("sessions: two runs of one instance")
    return message
