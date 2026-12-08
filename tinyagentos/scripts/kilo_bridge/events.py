"""Pure mapping: kilo serve SSE events onto taOS's 6 reply kinds.

kilo serve speaks the same HTTP/SSE server API the repo's adapter layer
already drives for the upstream project it forked (POST /session, POST
/session/{id}/prompt_async, GET /event), so this mapper is a verbatim port
of that adapter's pure event mapper: same signature, same event shapes,
same output. Vendored instead of imported so the bridge package stays
self-contained inside the agent container (the deployer pushes only this
directory's .py files). The drift guard test compares the two mappings on
the same fixture frames so the two cannot diverge silently.

taOS reply kinds: delta | final | tool_call | tool_result | reasoning | error
"""
from __future__ import annotations


def map_server_event(evt: dict, state: dict) -> list[tuple[str, dict]]:
    """Map one kilo serve SSE event dict onto zero or more (kind, payload) tuples.

    Args:
        evt:   Parsed JSON dict from a ``data: ...`` SSE line.
        state: Mutable dict shared across a single turn:
               - ``"session_id"``    - the session we own (set before streaming).
               - ``"text"``          - accumulated final-text buffer (str).
               - ``"done"``          - True once session.idle fires.
               - ``"switched_model"``- last model reported by session.next.model.switched.

    Returns:
        List of ``(kind, payload)`` where ``kind`` is one of the 6 reply
        kinds and ``payload`` is kwargs for ``record_reply``. Returns ``[]``
        for events we ignore or that belong to a different session.
    """
    evt_type = evt.get("type", "")
    props = evt.get("properties") or {}
    our_session = state.get("session_id")

    # Helper: does this event belong to our session?
    def _our(sid_key: str = "sessionID") -> bool:
        if our_session is None:
            return True  # before session is established; accept
        return props.get(sid_key) == our_session

    # ------------------------------------------------------------------ ignore
    if evt_type in ("server.connected", "session.created", "message.updated"):
        return []

    # -------------------------------------------- streaming text / reasoning
    if evt_type == "message.part.delta":
        if not _our():
            return []
        field = props.get("field", "")
        delta = props.get("delta", "")
        if field == "text":
            state["text"] = state.get("text", "") + delta
            return [("delta", {"content": delta})]
        if field == "reasoning":
            return [("reasoning", {"content": delta})]
        return []

    # -------------------------------------------- part reached a new state
    if evt_type == "message.part.updated":
        part = props.get("part") or {}
        part_type = part.get("type", "")
        if part_type != "tool":
            return []
        # Only act on parts that belong to our session (best-effort: part
        # objects don't always carry sessionID; we accept if no filter hits).
        part_session = part.get("sessionID") or props.get("sessionID")
        if our_session and part_session and part_session != our_session:
            return []

        call_id = part.get("callID") or part.get("id", "")
        tool_name = part.get("tool") or part.get("name", "")
        tool_input = part.get("input") or {}
        part_state = part.get("state") or {}
        status = part_state.get("status", "")

        results: list[tuple[str, dict]] = []

        # A "started" / "calling" status = tool invocation begun.
        if status in ("started", "calling", "running"):
            results.append(("tool_call", {
                "tool": tool_name,
                "args": tool_input,
                "call_id": call_id,
            }))
        # A "completed" / "success" status = tool finished with output.
        elif status in ("completed", "success"):
            output = part_state.get("output") or part_state.get("result") or ""
            results.append(("tool_result", {
                "tool": tool_name,
                "result": output,
                "success": True,
                "call_id": call_id,
            }))
        # An "error" status = tool failed.
        elif status in ("error", "failed"):
            err_msg = (
                part_state.get("error")
                or part_state.get("message")
                or f"tool '{tool_name}' failed"
            )
            results.append(("tool_result", {
                "tool": tool_name,
                "result": err_msg,
                "success": False,
                "call_id": call_id,
            }))
        # Unknown status: no emit; caller can re-examine on next update.
        return results

    # -------------------------------------------- native model switched
    if evt_type == "session.next.model.switched":
        # Record for reverse reconcile; do NOT emit a reply kind.
        state["switched_model"] = props.get("model")
        return []

    # -------------------------------------------- turn complete
    if evt_type == "session.idle":
        if not _our():
            return []
        accumulated = state.get("text", "")
        state["done"] = True
        return [("final", {"content": accumulated})]

    # -------------------------------------------- unrecognised
    return []
