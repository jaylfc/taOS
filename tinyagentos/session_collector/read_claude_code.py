"""What a line of a Claude Code session file says (seen with 2.1.357).

Lines of type "user" also hold tool results, mail from other agents, notes of
the program and summaries. Only ``origin.kind == "human"`` was typed by a
person; everything else is left out, however much it looks like it.
"""
from __future__ import annotations

import glob
import json
import os
import re
from datetime import datetime

from tinyagentos.coding_live.pages import MAX_TITLE, clean
from tinyagentos.session_collector.read_session import CannotRead, Line

_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.ASCII)
_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,64}", re.ASCII)
_CALL = re.compile(r"[A-Za-z0-9_-]{1,80}", re.ASCII)
# Their "description" is a label for the person. In any other tool it can be content.
_LABELLED = {"Agent", "Bash", "Monitor", "Task"}
# The program wraps a command typed with "!" or "/" and its output in these. Never seen
# marked as typed by a person; if it ever is, the words still stay here.
_WRAPPED = re.compile(r"\s*<(bash-(input|stdout|stderr)|local-command-[a-z]+|command-[a-z]+|system-reminder|"
                      r"task-notification|channel|tool_result)\b", re.ASCII)
_NOT_SHOWN = {"thinking", "redacted_thinking", "tool_result", "image", "document"}
# Bookkeeping of the program. A type that is not here and not read below is counted.
_BOOKS = {
    "agent-name", "ai-title", "artifact-autoreact-ledger", "api-request", "api-request-blob", "api-request-route", "api-request-shape",
    "atis-latch", "bridge-session", "call-started", "cost-state", "custom-title", "data-flow-records", "derived-from",
    "file-history-delta", "file-history-snapshot",
    "last-prompt", "mode", "permission-mode", "pr-link", "progress", "queue-operation", "session-owner",
    "summary", "system", "tag", "tools-used",
}


def session_file(session_id: str, home: str) -> str:
    """The one file of this session. Two of them: none, rather than the wrong one."""
    if _ID.fullmatch(session_id) is None:
        raise CannotRead("not a session of Claude Code")
    found = glob.glob(os.path.join(glob.escape(home), ".claude", "projects", "*", f"{session_id}.jsonl"))
    if len(found) != 1:
        raise CannotRead("the session's file was not found" if not found else "the session has more than one file")
    return found[0]


def understand(line: dict) -> Line:
    kind = line.get("type")
    if not isinstance(kind, str):
        return Line(unknown=1)
    if kind in _BOOKS or line.get("isSidechain") is True:  # a helper's work is not the session's talk
        return Line()
    when = _when(line.get("timestamp"))
    if kind == "attachment":
        note = line.get("attachment")
        if isinstance(note, dict) and note.get("type") == "queued_command" and note.get("commandMode") == "prompt":
            return _typed(note, note.get("prompt"), when)
        return Line()
    message = line.get("message")
    if kind not in ("user", "assistant") or not isinstance(message, dict):
        return Line(unknown=1)
    if kind == "assistant":
        return _agent(line, message.get("content"), when)
    if line.get("isCompactSummary") is True:
        return Line(entries=[{"kind": "note", "text": "The earlier part was summarised", **when}])
    out = _typed(line, message.get("content"), when)
    if isinstance(message.get("content"), list):
        for block in message["content"]:
            if isinstance(block, dict) and block.get("type") == "tool_result" and _call(block.get("tool_use_id")):
                out.finished[block["tool_use_id"]] = block.get("is_error") is not True
    return out


def step(line: dict, number: int) -> tuple[str, str] | None:
    """The call that is entry *number* of this line, and what it ran."""
    entries = understand(line).entries
    if number >= len(entries) or entries[number]["kind"] != "tool" or "call" not in entries[number]:
        return None
    call = entries[number]["call"]
    given = next(b.get("input") for b in line["message"]["content"] if isinstance(b, dict) and b.get("id") == call)
    if entries[number]["tool"] == "Bash" and isinstance(given, dict) and isinstance(given.get("command"), str):
        return call, given["command"]
    if isinstance(given, dict):
        return call, "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in given.items())
    return call, ""


def outcome(line: dict, call: str) -> str | None:
    """What came back for this call, if this line says it."""
    message = line.get("message")
    if line.get("type") != "user" or line.get("isSidechain") is True or not isinstance(message, dict) \
            or not isinstance(message.get("content"), list):
        return None
    for block in message["content"]:
        if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("tool_use_id") == call:
            got = block.get("content")
            if isinstance(got, str):
                return got
            parts = [b for b in got if isinstance(b, dict)] if isinstance(got, list) else []
            return "\n".join(b["text"] if isinstance(b.get("text"), str) else f"({b.get('type')})" for b in parts)
    return None


def _when(value: object) -> dict:
    try:
        stamp = datetime.fromisoformat(value) if isinstance(value, str) and len(value) <= 40 else None
    except ValueError:
        stamp = None
    return {"at": stamp.isoformat()} if stamp is not None and stamp.tzinfo is not None else {}


def _call(value: object) -> bool:
    return isinstance(value, str) and _CALL.fullmatch(value) is not None


def _typed(marks: dict, content: object, when: dict) -> Line:
    origin = marks.get("origin")
    if marks.get("isMeta") is True:
        return Line()
    if not isinstance(origin, dict):
        # An older Claude Code did not say who wrote it: not shown, but counted.
        only_results = isinstance(content, list) and all(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
        return Line(unknown=0 if only_results else 1)
    if origin.get("kind") != "human":
        return Line()
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    if not isinstance(blocks, list):
        return Line(unknown=1)
    out = Line()
    for block in blocks:
        words = block.get("text") if isinstance(block, dict) else None
        if isinstance(words, str) and _WRAPPED.match(words):
            out.entries.append({"kind": "note", "text": "A command or a note of the program", **when})
            continue
        _text(out, "user", block, when)
        if isinstance(block, dict) and block.get("type") == "image":
            out.entries.append({"kind": "note", "text": "A picture", **when})
    return out


def _agent(line: dict, content: object, when: dict) -> Line:
    if line.get("isApiErrorMessage") is True:
        return Line(entries=[{"kind": "note", "text": "The model could not be reached", **when}])
    if not isinstance(content, list):
        return Line(unknown=1)
    out = Line()
    for block in content:
        if isinstance(block, dict) and block.get("type") in ("tool_use", "server_tool_use"):
            entry = {"kind": "tool", "tool": "tool", **when}
            if isinstance(block.get("name"), str) and _NAME.fullmatch(block["name"]):
                entry["tool"] = block["name"]
            given = block.get("input")
            if entry["tool"] in _LABELLED and isinstance(given, dict) and isinstance(given.get("description"), str):
                entry["title"] = " ".join(clean(given["description"], MAX_TITLE)[0].split())
            if _call(block.get("id")):
                entry["call"] = block["id"]
            out.entries.append(entry)
        else:
            _text(out, "agent", block, when)
    return out


def _text(out: Line, kind: str, block: object, when: dict) -> None:
    if not isinstance(block, dict) or not isinstance(block.get("type"), str):
        out.unknown += 1
    elif block.get("type") == "text" and isinstance(block.get("text"), str):
        text, cut = clean(block["text"])
        if text.strip():
            out.entries.append({"kind": kind, "text": text, **({"cut": True} if cut else {}), **when})
    elif block.get("type") not in _NOT_SHOWN and not block["type"].endswith("_tool_result"):
        out.unknown += 1
