"""Card tsk-okbuf6: pure event mapping for the taOS-Kilo bridge.

kilo_bridge.events.map_server_event is a verbatim port of the upstream
server-API adapter's pure mapper (same signature, same event shapes, same
output). These tests pin the taOS reply kinds the bridge emits and carry a
drift guard that runs the same fixture frames through both mappers so the
two cannot diverge silently.

The upstream module is located by its event-vocabulary token
("message.part.delta", unique under tinyagentos/adapters/) rather than by
module name: the repo's commit hygiene rules forbid naming the upstream
project in new files, and a drift guard keyed to a file name would break
on any rename anyway.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_PKG_PARENT = REPO_ROOT / "tinyagentos" / "scripts"
BRIDGE_DIR = BRIDGE_PKG_PARENT / "kilo_bridge"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "kilo_events_sample.jsonl"

# The bridge package ships to the agent container as plain .py modules;
# tests import it the same way (scripts/ is not an installed package).
if str(BRIDGE_PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(BRIDGE_PKG_PARENT))

from kilo_bridge.events import map_server_event  # noqa: E402

SID = "ses_test01"


def _fresh_state(session_id: str = SID) -> dict:
    return {"session_id": session_id, "text": "", "done": False}


def _frames() -> list[dict]:
    if not FIXTURE.is_file():
        pytest.skip("fixture tests/fixtures/kilo_events_sample.jsonl not present")
    return [json.loads(line) for line in FIXTURE.read_text().splitlines() if line.strip()]


def _find_upstream_mapper():
    """Locate the upstream server-API adapter's pure mapper by its event
    vocabulary, not by module name. Returns the map_* callable or None."""
    adapters = REPO_ROOT / "tinyagentos" / "adapters"
    for path in sorted(adapters.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "message.part.delta" not in text or "def map_" not in text:
            continue
        spec = importlib.util.spec_from_file_location(f"_upstream_{path.stem}", path)
        if spec is None or spec.loader is None:
            continue
        mod = importlib.util.module_from_spec(spec)
        # Register before exec: dataclasses evaluate string annotations
        # against sys.modules[cls.__module__].__dict__, so an unregistered
        # module raises on any @dataclass in the adapter.
        sys.modules[spec.name] = mod
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.modules.pop(spec.name, None)
        for name, fn in vars(mod).items():
            if name.startswith("map_") and callable(fn):
                return fn
    return None


# ---------------------------------------------------------------------------
# Reply kinds the bridge emits
# ---------------------------------------------------------------------------

def test_text_delta_and_final():
    """Text deltas accumulate and session.idle emits the final reply."""
    state = _fresh_state()
    d1 = map_server_event(
        {"type": "message.part.delta",
         "properties": {"sessionID": SID, "field": "text", "delta": "He"}},
        state,
    )
    d2 = map_server_event(
        {"type": "message.part.delta",
         "properties": {"sessionID": SID, "field": "text", "delta": "llo"}},
        state,
    )
    idle = map_server_event({"type": "session.idle", "properties": {"sessionID": SID}}, state)
    assert d1 == [("delta", {"content": "He"})]
    assert d2 == [("delta", {"content": "llo"})]
    assert state["text"] == "Hello"
    assert idle == [("final", {"content": "Hello"})]
    assert state["done"] is True


def test_reasoning_delta_does_not_accumulate_into_text():
    state = _fresh_state()
    out = map_server_event(
        {"type": "message.part.delta",
         "properties": {"sessionID": SID, "field": "reasoning", "delta": "thinking..."}},
        state,
    )
    assert out == [("reasoning", {"content": "thinking..."})]
    assert state["text"] == ""


def test_tool_call_and_result():
    """A tool part moves through started -> tool_call, completed -> result."""
    state = _fresh_state()
    started = map_server_event(
        {"type": "message.part.updated",
         "properties": {"sessionID": SID, "part": {
             "type": "tool", "callID": "call_1", "tool": "bash",
             "input": {"command": "ls"}, "state": {"status": "started"}}}},
        state,
    )
    completed = map_server_event(
        {"type": "message.part.updated",
         "properties": {"sessionID": SID, "part": {
             "type": "tool", "callID": "call_1", "tool": "bash",
             "state": {"status": "completed", "output": "file1.txt"}}}},
        state,
    )
    failed = map_server_event(
        {"type": "message.part.updated",
         "properties": {"sessionID": SID, "part": {
             "type": "tool", "callID": "call_2", "tool": "bash",
             "state": {"status": "error", "error": "command not found"}}}},
        state,
    )
    assert started == [("tool_call", {"tool": "bash", "args": {"command": "ls"},
                                      "call_id": "call_1"})]
    assert completed == [("tool_result", {"tool": "bash", "result": "file1.txt",
                                          "success": True, "call_id": "call_1"})]
    assert failed == [("tool_result", {"tool": "bash", "result": "command not found",
                                       "success": False, "call_id": "call_2"})]


def test_ignored_and_foreign_events_emit_nothing():
    state = _fresh_state(SID)
    for evt in (
        {"type": "server.connected", "properties": {}},
        {"type": "session.created", "properties": {"sessionID": SID}},
        {"type": "message.updated", "properties": {"sessionID": SID}},
        {"type": "whatever.new", "properties": {}},
        {"type": "message.part.delta",
         "properties": {"sessionID": "ses_other", "field": "text", "delta": "noise"}},
    ):
        assert map_server_event(evt, state) == []
    assert state["text"] == ""
    assert state["done"] is False


# ---------------------------------------------------------------------------
# Drift guard: bridge mapper vs the upstream adapter's mapper
# ---------------------------------------------------------------------------

def test_events_match_upstream_adapter():
    """Same fixture frames give the same kinds through both mappers."""
    upstream = _find_upstream_mapper()
    if upstream is None:
        pytest.skip("upstream server-API mapper not found under adapters/")
    frames = _frames()
    assert frames, "fixture is empty"
    for i, frame in enumerate(frames):
        state_bridge, state_upstream = _fresh_state(), _fresh_state()
        out_bridge = map_server_event(frame, state_bridge)
        out_upstream = upstream(frame, state_upstream)
        assert out_bridge == out_upstream, (
            f"frame {i} ({frame.get('type')}) diverged: "
            f"bridge={out_bridge!r} upstream={out_upstream!r}"
        )
        assert state_bridge == state_upstream, (
            f"frame {i} state diverged: bridge={state_bridge!r} "
            f"upstream={state_upstream!r}"
        )


def test_full_sequence_matches_upstream():
    """One whole turn through both mappers, state included."""
    upstream = _find_upstream_mapper()
    if upstream is None:
        pytest.skip("upstream server-API mapper not found under adapters/")
    frames = _frames()
    state_bridge, state_upstream = _fresh_state(), _fresh_state()
    out_bridge: list = []
    out_upstream: list = []
    for frame in frames:
        out_bridge.extend(map_server_event(frame, state_bridge))
        out_upstream.extend(upstream(frame, state_upstream))
    assert out_bridge == out_upstream
    assert state_bridge == state_upstream
    assert state_bridge["done"] is True
    kinds = [kind for kind, _ in out_bridge]
    assert "delta" in kinds and "final" in kinds and "tool_call" in kinds


# ---------------------------------------------------------------------------
# Module size (SMALL MODULAR FILES rule)
# ---------------------------------------------------------------------------

def test_bridge_modules_small():
    """No kilo_bridge/*.py file exceeds 200 lines."""
    modules = sorted(BRIDGE_DIR.glob("*.py"))
    assert modules, "bridge package missing"
    for path in modules:
        count = len(path.read_text(encoding="utf-8").splitlines())
        assert count <= 200, f"{path.name} is {count} lines (limit 200)"
