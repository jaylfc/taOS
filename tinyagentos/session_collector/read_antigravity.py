"""What a line of an Antigravity CLI session file says (seen with agy 1.6.4).

A line the person typed carries their words between ``<USER_REQUEST>`` tags.
What the program adds after that, and the agent's thinking, stays off the page.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime

from tinyagentos.coding_live.pages import MAX_TITLE, clean
from tinyagentos.session_collector.read_session import CannotRead, Line

_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.ASCII)
_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,64}", re.ASCII)
_CALL = re.compile(r"[A-Za-z0-9_-]{1,80}", re.ASCII)
_OPEN = "<USER_REQUEST>"
_CLOSE = "</USER_REQUEST>"
# The devices know the tool names of Claude Code, so these go out under those names.
_AS_CLAUDE = {
    "run_command": "Bash",
    "manage_task": "Bash",
    "schedule": "Bash",
    "read_file": "Read",
    "edit_file": "Edit",
    "write_file": "Write",
    "search_web": "WebSearch",
    "invoke_subagent": "Agent",
    "manage_subagents": "Agent",
}
_GOOD = {"DONE", "RUNNING"}  # RUNNING keeps going in the background; the call itself is over
_BAD = {"ERROR", "INVALID"}


def session_file(session_id: str, home: str) -> str:
    """The transcript of this conversation. A bad id, or no file: none."""
    if not isinstance(session_id, str) or _ID.fullmatch(session_id) is None:
        raise CannotRead("not a session of the Antigravity CLI")
    path = os.path.join(
        home, ".gemini", "antigravity-cli", "brain", session_id, ".system_generated", "logs", "transcript.jsonl")
    if not os.path.isfile(path):
        raise CannotRead("the session's file was not found")
    return path


def understand(line: dict) -> Line:
    if not isinstance(line, dict):
        return Line(unknown=1)
    kind = line.get("type")
    if not isinstance(kind, str) or not kind:
        return Line(unknown=1)
    when = _when(line.get("created_at"))
    if kind == "SYSTEM_MESSAGE":  # a note of the program: not shown, and not counted as unknown
        return Line()
    if kind == "CHECKPOINT":
        return Line(entries=[{"kind": "note", "text": "The earlier part was summarised", **when}])
    if kind == "USER_INPUT":
        if line.get("source") != "USER_EXPLICIT":
            return Line()
        return _typed(line.get("content"), when)
    if kind == "PLANNER_RESPONSE":
        return _agent(line, when)
    if kind == "GENERIC":
        return _result(line)
    return Line(unknown=1)


def step(line: dict, number: int) -> tuple[str, str] | None:
    """The call that is entry *number* of this line, and what it ran."""
    if not isinstance(line, dict):
        return None
    entries = understand(line).entries
    if isinstance(number, bool) or not isinstance(number, int) or number < 0 or number >= len(entries):
        return None
    entry = entries[number]
    if entry.get("kind") != "tool" or "call" not in entry:
        return None
    call = entry["call"]
    spec = _spec(line, call)
    if spec is None:
        return call, ""
    name, args = spec.get("name"), spec.get("args")
    if name == "run_command":
        command = args.get("CommandLine") if isinstance(args, dict) else None
        return call, command if isinstance(command, str) else ""
    if isinstance(args, dict):
        return call, "\n".join(
            f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in args.items())
    return call, ""


def outcome(line: dict, call: str) -> str | None:
    """What came back for this call, if this line says it."""
    if not isinstance(line, dict) or line.get("type") != "GENERIC":
        return None
    step_index = _index(line.get("step_index"))
    if step_index is None or str(step_index) != call:
        return None
    content = line.get("content")
    return content if isinstance(content, str) else None


def _when(value: object) -> dict:
    try:
        stamp = datetime.fromisoformat(value) if isinstance(value, str) and len(value) <= 40 else None
    except ValueError:
        stamp = None
    return {"at": stamp.isoformat()} if stamp is not None and stamp.tzinfo is not None else {}


def _index(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _typed(content: object, when: dict) -> Line:
    if not isinstance(content, str):
        return Line(unknown=1)
    start = content.find(_OPEN)
    if start < 0:
        return Line(unknown=1)
    start += len(_OPEN)
    end = content.find(_CLOSE, start)
    if end < 0:
        return Line(unknown=1)
    entry = _words("user", content[start:end], when)
    return Line(entries=[entry] if entry is not None else [])


def _agent(line: dict, when: dict) -> Line:
    out = Line()
    content = line.get("content")
    if isinstance(content, str):
        entry = _words("agent", content, when)
        if entry is not None:
            out.entries.append(entry)
    calls = line.get("tool_calls")
    if not calls:
        return out
    if not isinstance(calls, list):
        return out
    # Call i of the answer at step P is finished by the line whose step_index is P + 1 + i.
    step_index = _index(line.get("step_index"))
    for i, call in enumerate(calls):
        if not isinstance(call, dict):
            out.unknown += 1
            continue
        entry = {"kind": "tool", "tool": _tool_name(call.get("name")), **when}
        title = _title(call.get("name"), call.get("args"))
        if title:
            entry["title"] = title
        if step_index is not None:
            call_id = str(step_index + 1 + i)
            if _CALL.fullmatch(call_id):
                entry["call"] = call_id
        out.entries.append(entry)
    return out


def _result(line: dict) -> Line:
    step_index = _index(line.get("step_index"))
    if step_index is None:
        return Line(unknown=1)
    call = str(step_index)
    if _CALL.fullmatch(call) is None:
        return Line(unknown=1)
    status = line.get("status")
    if not isinstance(status, str):
        return Line()
    if status in _GOOD:
        return Line(finished={call: True})
    if status in _BAD:
        return Line(finished={call: False})
    return Line()


def _words(kind: str, text: str, when: dict) -> dict | None:
    cleaned, cut = clean(text)
    if not cleaned.strip():
        return None
    entry = {"kind": kind, "text": cleaned, **when}
    if cut:
        entry["cut"] = True
    return entry


def _tool_name(name: object) -> str:
    if not isinstance(name, str):
        return "tool"
    mapped = _AS_CLAUDE.get(name)
    if mapped is not None:
        return mapped
    if _NAME.fullmatch(name):
        return name
    return "tool"


def _title(name: object, args: object) -> str | None:
    """A label for the person. The command and the other arguments stay out of the entry."""
    if name != "run_command" or not isinstance(args, dict):
        return None
    summary = args.get("toolSummary")
    if not isinstance(summary, str):
        return None
    title = " ".join(clean(summary, MAX_TITLE)[0].split())
    return title or None


def _spec(line: dict, call: str) -> dict | None:
    calls = line.get("tool_calls")
    step_index = _index(line.get("step_index"))
    if not isinstance(calls, list) or step_index is None:
        return None
    try:
        i = int(call) - step_index - 1
    except ValueError:
        return None
    if i < 0 or i >= len(calls) or not isinstance(calls[i], dict):
        return None
    return calls[i]
