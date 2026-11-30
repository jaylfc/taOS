"""Where the agent's work runs: this phone or the person's home GPU.

``model_routing`` is a user choice with three values:

* ``split`` (default) -- the phone answers commands, reads files and checks
  state; edits, state changes, multi-step tasks and long conversations go to
  the home GPU, queued when it is offline.
* ``home`` -- everything goes to the home GPU when reachable (queued when it
  is not); the phone answers only if the person asks.
* ``phone`` -- everything runs on the phone.

The classifier decides from the tool the agent is about to call (read-only
tools vs writing tools) and the prompt size (a prompt over 4000 tokens is
long context). ``ROUTING_TABLE`` is the single pinned table: each class maps
to a destination per setting, and a test asserts every cell.

When the home GPU is not reachable, a home-bound request is queued and the
person sees ``QUEUED_MESSAGE``; it runs when the home computer is reachable.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SPLIT = "split"
HOME = "home"
PHONE = "phone"
DEFAULT = SPLIT

VALUES = frozenset({SPLIT, HOME, PHONE})

LOCAL = "local"      # run on this phone
HOME_ROUTE = "home"  # run on the person's home GPU

# A prompt longer than this many tokens is long context (home in split).
LONG_CONTEXT_TOKENS = 4000

# Shown to the person when a home-GPU request is queued because the home
# computer is not reachable.
QUEUED_MESSAGE = "will run when your home computer is reachable"

QUEUE_FILE = "model_routing_queue.json"


class ModelRoutingError(ValueError):
    """Raised for an invalid model_routing value."""


def coerce_routing(value: str) -> str:
    """Return *value* if it is a valid routing, else raise ModelRoutingError."""
    if value not in VALUES:
        raise ModelRoutingError(f"invalid model_routing {value!r}, must be one of {sorted(VALUES)}")
    return value


# Read-only tools: commands, reads, state checks, look-ups. Run on the phone
# in split mode.
READ_ONLY_TOOLS = frozenset({
    "run_command", "check_command",
    "read_file", "list_directory", "grep_file", "glob_files",
    "get_state", "check_state", "look_up", "search_memory",
})

# Writing tools: edits and deletes.
EDIT_TOOLS = frozenset({"edit_file", "write_file", "delete_file"})

# State changes: updating stored state or lists.
STATE_CHANGE_TOOLS = frozenset({"update_state", "create_list", "append_list"})

# class -> {setting -> destination}. Pinned by tests; each cell routes as
# declared in the spec.
ROUTING_TABLE: dict[str, dict[str, str]] = {
    "run_check":    {SPLIT: LOCAL, HOME: HOME_ROUTE, PHONE: LOCAL},
    "read":         {SPLIT: LOCAL, HOME: HOME_ROUTE, PHONE: LOCAL},
    "look_up":      {SPLIT: LOCAL, HOME: HOME_ROUTE, PHONE: LOCAL},
    "edit":         {SPLIT: HOME_ROUTE, HOME: HOME_ROUTE, PHONE: LOCAL},
    "state_change": {SPLIT: HOME_ROUTE, HOME: HOME_ROUTE, PHONE: LOCAL},
    "multi_step":   {SPLIT: HOME_ROUTE, HOME: HOME_ROUTE, PHONE: LOCAL},
    "long_context": {SPLIT: HOME_ROUTE, HOME: HOME_ROUTE, PHONE: LOCAL},
}


def route_for_class(cls: str, setting: str = DEFAULT) -> str:
    """Return the destination (``local`` or ``home``) for a class under a setting.

    The table itself is the source of truth pinned by tests.
    """
    coerce_routing(setting)
    if cls not in ROUTING_TABLE:
        raise KeyError(f"unknown routing class {cls!r}")
    return ROUTING_TABLE[cls][setting]


def _tool_class(tool: str | None) -> str | None:
    if tool is None:
        return None
    if tool in EDIT_TOOLS:
        return "edit"
    if tool in STATE_CHANGE_TOOLS:
        return "state_change"
    if tool in READ_ONLY_TOOLS:
        if tool in ("run_command", "check_command"):
            return "run_check"
        if tool == "read_file":
            return "read"
        return "look_up"
    return None


def count_tokens(prompt: str) -> int:
    """Cheap whitespace token count, good enough for the long-context threshold."""
    return len(prompt.split())


def request_class(
    tool: str | None = None,
    *,
    prompt: str = "",
    is_multi_step: bool = False,
    token_count: int | None = None,
) -> str | None:
    """Classify a request into one of the ``ROUTING_TABLE`` classes, or None.

    Precedence: multi-step, then long context (prompt over 4000 tokens), then
    the tool's class. An unknown tool (or no tool) classifies as None.
    """
    if is_multi_step:
        return "multi_step"
    if token_count is None:
        token_count = count_tokens(prompt)
    if token_count > LONG_CONTEXT_TOKENS:
        return "long_context"
    return _tool_class(tool)


def classify_request(
    prompt: str = "",
    tool: str | None = None,
    *,
    setting: str = DEFAULT,
    is_multi_step: bool = False,
    token_count: int | None = None,
) -> str:
    """Return the destination (``local`` or ``home``) for a request.

    ``setting`` must be one of ``split``, ``home`` or ``phone`` (default
    ``split``). Under ``phone`` everything runs locally; under ``home``
    everything goes to the home GPU; under ``split`` the class table decides.
    """
    coerce_routing(setting)
    if setting == PHONE:
        return LOCAL
    if setting == HOME:
        return HOME_ROUTE
    cls = request_class(tool, prompt=prompt, is_multi_step=is_multi_step, token_count=token_count)
    if cls is None:
        return LOCAL
    return route_for_class(cls, SPLIT)


# ---------------------------------------------------------------------------
# Queueing for when the home GPU is not reachable
# ---------------------------------------------------------------------------


@dataclass
class QueuedRequest:
    id: str
    prompt: str
    tool: str | None
    setting: str
    route: str
    created_at: float = field(default_factory=time.time)


def _queue_path(data_dir: Path | str) -> Path:
    return Path(data_dir) / QUEUE_FILE


def _load_queue(data_dir: Path | str) -> list[dict[str, Any]]:
    path = _queue_path(data_dir)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError):
        logger.warning("model routing queue %s unreadable; starting empty", path)
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("model routing queue %s is not valid JSON; starting empty", path)
        return []
    if not isinstance(data, list):
        return []
    return data


def _save_queue(data_dir: Path | str, items: list[dict[str, Any]]) -> None:
    path = _queue_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")


def enqueue(data_dir: Path | str, prompt: str, tool: str | None, setting: str, route: str) -> QueuedRequest:
    """Store a home-bound request because the home GPU is not reachable."""
    coerce_routing(setting)
    items = _load_queue(data_dir)
    req = QueuedRequest(
        id=uuid.uuid4().hex,
        prompt=prompt,
        tool=tool,
        setting=setting,
        route=route,
    )
    items.append({
        "id": req.id,
        "prompt": req.prompt,
        "tool": req.tool,
        "setting": req.setting,
        "route": req.route,
        "created_at": req.created_at,
    })
    _save_queue(data_dir, items)
    return req


def list_queued(data_dir: Path | str) -> list[QueuedRequest]:
    """Return every queued request, oldest first."""
    out: list[QueuedRequest] = []
    for item in _load_queue(data_dir):
        out.append(QueuedRequest(
            id=str(item.get("id", "")),
            prompt=str(item.get("prompt", "")),
            tool=item.get("tool"),
            setting=str(item.get("setting", DEFAULT)),
            route=str(item.get("route", LOCAL)),
            created_at=float(item.get("created_at", 0.0) or 0.0),
        ))
    out.sort(key=lambda r: r.created_at)
    return out


def pop_queued(data_dir: Path | str) -> QueuedRequest | None:
    """Remove and return the oldest queued request, or None if empty."""
    items = _load_queue(data_dir)
    if not items:
        return None
    item = items.pop(0)
    _save_queue(data_dir, items)
    return QueuedRequest(
        id=str(item.get("id", "")),
        prompt=str(item.get("prompt", "")),
        tool=item.get("tool"),
        setting=str(item.get("setting", DEFAULT)),
        route=str(item.get("route", LOCAL)),
        created_at=float(item.get("created_at", 0.0) or 0.0),
    )


def clear_queued(data_dir: Path | str) -> int:
    """Drop every queued request; returns how many were dropped."""
    items = _load_queue(data_dir)
    if not items:
        return 0
    _save_queue(data_dir, [])
    return len(items)


@dataclass
class RouteDecision:
    route: str          # LOCAL or HOME_ROUTE
    queued: bool        # True when the home GPU is unreachable and it is queued
    message: str | None # QUEUED_MESSAGE when queued, else None


async def is_home_reachable(memory_url: str, timeout: float = 3.0) -> bool:
    """Probe the home computer (taOSmd /health). True when reachable."""
    import httpx

    url = (memory_url or "").rstrip("/")
    if not url:
        return False
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{url}/health")
            return resp.status_code == 200
    except Exception:  # noqa: BLE001 -- any network failure means unreachable
        return False


async def decide(
    prompt: str = "",
    tool: str | None = None,
    config: Any = None,
    *,
    is_multi_step: bool = False,
    token_count: int | None = None,
    reachable: bool | None = None,
) -> RouteDecision:
    """Decide where a request runs and whether it must be queued.

    ``config`` provides ``model_routing`` and ``memory_url``. When the
    decision is home-bound and the home computer is not reachable, the
    request is queued and ``message`` carries QUEUED_MESSAGE.
    """
    setting = getattr(config, "model_routing", DEFAULT) if config is not None else DEFAULT
    route = classify_request(
        prompt=prompt, tool=tool, setting=setting, is_multi_step=is_multi_step, token_count=token_count,
    )
    if route == LOCAL:
        return RouteDecision(route=LOCAL, queued=False, message=None)
    # route == HOME_ROUTE: only queue when the home computer is unreachable.
    if reachable is None:
        reachable = await is_home_reachable(getattr(config, "memory_url", "") if config is not None else "")
    if reachable:
        return RouteDecision(route=HOME_ROUTE, queued=False, message=None)
    if config is not None:
        data_dir = getattr(config, "config_path", None)
        if data_dir is not None:
            data_dir = Path(data_dir).parent
        else:
            data_dir = Path(".")
    else:
        data_dir = Path(".")
    enqueue(data_dir, prompt, tool, setting, HOME_ROUTE)
    return RouteDecision(route=HOME_ROUTE, queued=True, message=QUEUED_MESSAGE)
