"""The agent's OWN list, through the four MCP tools (tsk-2g3oow).

list_show, list_add, list_change and list_order act on the list of the agent
who is SIGNED IN. Identity comes from the credential, never from an argument:
no tool takes an agent name, and a made-up extra argument is REFUSED, not
ignored. The store (``AgentListStore``, the same one the REST routes use)
enforces the rest: done needs proof, dropped needs a reason, and every change
carries the version it is based on, so a change made meanwhile is refused, not
overwritten.

An item may carry a ``question_id`` linking it to a question the agent asked
(``list_add`` and ``list_change`` take it). Only a question THIS agent asked is
accepted; any other id gets the same answer as one that does not exist, so the
argument is no existence oracle. When the person answers that question the item
goes back to ``open`` (the store's reopen, wired on the answer); an item put in
``asks`` on a question that no longer waits goes back in the same call.

The old ``todo_`` tools (a person's own list, owner-based) stay exactly as they
are in :mod:`tinyagentos.tools.todo_tools`; nothing here touches them.
"""

from __future__ import annotations

import logging

from fastapi import Request

from tinyagentos.decision_events import reopen_asked_list_items
from tinyagentos.routes.agent_list_support import announce_agent_changes
from tinyagentos.todo.agent_list_store import ConflictError
from tinyagentos.tools.agent_identity import signed_in_agent

logger = logging.getLogger(__name__)

# The arguments each tool accepts. ``agent_name`` is injected by the dispatch
# layer (execute_skill) from the credential and is stripped before validation;
# anything else outside the fixed set is a made-up argument and is refused.
_ALLOWED = {
    "list_show": {"state"},
    "list_add": {"text", "asked", "question_id"},
    "list_change": {"item_id", "state", "text", "proof", "reason", "base_version",
                    "question_id"},
    "list_order": {"items"},
}

# The states list_show may filter by and list_change may set (the store's
# full machine).
_STATES = ("open", "working", "asks", "done", "dropped")


def _refuse_unknown(tool: str, args: dict) -> dict | None:
    """Refuse any argument outside the tool's fixed set.

    Returns an error dict when there is a made-up argument, else ``None``. A
    made-up argument is refused, not ignored: an agent that invents one is told
    so, instead of having it silently dropped.

    ``agent_name`` is exempt: it is the signed-in agent's own identity, injected
    by the skill-exec route from the CREDENTIAL (and refused with a 403 there if
    a body value disagrees with it). It names the caller, never another agent,
    so it is not a made-up argument. No tool takes an agent name as an argument.
    """
    extra = set(args) - _ALLOWED[tool] - {"agent_name"}
    if extra:
        return {"error": f"{tool} does not take {', '.join(sorted(extra))}"}
    return None


def _store(request: Request):
    store = getattr(request.app.state, "agent_list_store", None)
    if store is None:
        raise RuntimeError("agent_list_store not available")
    return store


async def _question_owned_by_agent(request: Request, question_id: str, canonical: str) -> bool:
    """True when *question_id* is a decision THIS agent asked.

    The decision store records the asker in ``from_agent``: the canonical id
    (what an agent's own questions carry), or the configured name on older rows.
    Only those two count. A display name is not unique and a handle can move to
    another agent, so neither proves who asked. A value that IS a registry id
    names that agent only, also when another agent's configured name is spelled
    the same.
    """
    dstore = getattr(request.app.state, "decision_store", None)
    decision = await dstore.get(question_id) if dstore is not None else None
    asker = (decision or {}).get("from_agent") or ""
    if not asker:
        return False
    if asker == canonical:
        return True
    registry = getattr(request.app.state, "agent_registry", None)
    if registry is not None and await registry.get(asker) is not None:
        return False
    config = getattr(request.app.state, "config", None)
    return asker in {agent.get("name") for agent in getattr(config, "agents", None) or []
                     if agent.get("registry_canonical_id") == canonical}


async def _reopen_if_not_waiting(request: Request, item: dict) -> dict:
    """*item* as it stands, set back to ``open`` if it asks a question that no
    longer waits: nothing would ever reopen it.

    Call this AFTER the write. An answer is recorded before its own reopen runs,
    so one that lands meanwhile is seen here or finds the written item there.
    """
    if item["state"] != "asks" or not item.get("question_id"):
        return item
    dstore = getattr(request.app.state, "decision_store", None)
    decision = await dstore.get(item["question_id"]) if dstore is not None else None
    if decision is None or decision.get("status") == "pending":
        return item
    await reopen_asked_list_items(request, decision)
    return await _store(request).get_item(item["id"])


def _slim(item: dict) -> dict:
    """The fields list_show returns: what an agent needs, nothing internal.

    ``asked`` (the person's own words) is always returned; ``project_id`` and
    ``card_id`` are returned only when set, so an item with neither does not
    carry null noise.
    """
    out = {
        "id": item["id"],
        "text": item["text"],
        "state": item["state"],
        "position": item["position"],
        "version": item["version"],
        "asked": item.get("asked") or "",
    }
    for field in ("proof", "reason", "question_id"):
        if item.get(field):
            out[field] = item[field]
    for field in ("project_id", "card_id"):
        if item.get(field):
            out[field] = item[field]
    return out


async def execute_list_show(args: dict, request: Request) -> dict:
    """Show the items on the signed-in agent's own list, optionally by state."""
    args = args or {}
    err = _refuse_unknown("list_show", args)
    if err:
        return err
    state = args.get("state")
    if state is not None and state not in _STATES:
        return {"error": f"unknown state: {state!r}"}
    try:
        signed_in = await signed_in_agent(request)
        if signed_in is None:
            return {"error": "list_show requires an agent sign-in"}
        canonical = signed_in
        items = await _store(request).list_items(agent_id=canonical, state=state)
        return {"items": [_slim(i) for i in items]}
    except Exception:  # noqa: BLE001
        logger.exception("list_show failed")
        return {"error": "list_show failed"}


async def execute_list_add(args: dict, request: Request) -> dict:
    """Add an item to the signed-in agent's own list."""
    args = args or {}
    err = _refuse_unknown("list_add", args)
    if err:
        return err
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        return {"error": "list_add requires a 'text' string"}
    asked = args.get("asked", "")
    if asked is None:
        asked = ""
    if not isinstance(asked, str):
        return {"error": "list_add 'asked' must be a string"}
    question_id = args.get("question_id")
    if question_id is not None and not isinstance(question_id, str):
        return {"error": "list_add 'question_id' must be a string"}
    try:
        signed_in = await signed_in_agent(request)
        if signed_in is None:
            return {"error": "list_add requires an agent sign-in"}
        canonical = signed_in
        # A question this agent did not ask is refused with the same answer as
        # one that does not exist (no existence oracle).
        if question_id is not None:
            owned = await _question_owned_by_agent(request, question_id, canonical)
            if not owned:
                return {"error": "not found"}
        item = await _store(request).add_item(
            agent_id=canonical, text=text, asked=asked, added_by=canonical,
            question_id=question_id,
        )
        await announce_agent_changes(request, canonical, [item], "added")
        return {"ok": True, "item": _slim(item)}
    except ValueError as exc:
        return {"error": str(exc)}
    except Exception:  # noqa: BLE001
        logger.exception("list_add failed")
        return {"error": "list_add failed"}


async def execute_list_change(args: dict, request: Request) -> dict:
    """Change an item on the signed-in agent's own list."""
    args = args or {}
    err = _refuse_unknown("list_change", args)
    if err:
        return err
    item_id = args.get("item_id")
    if not isinstance(item_id, str) or not item_id:
        return {"error": "list_change requires an 'item_id' string"}
    base_version = args.get("base_version")
    # bool is a subclass of int in Python: base_version=True must be refused,
    # not accepted as the integer 1.
    if isinstance(base_version, bool) or not isinstance(base_version, int):
        return {"error": "list_change requires an integer 'base_version'"}
    state = args.get("state")
    if state is not None and state not in _STATES:
        return {"error": f"unknown state: {state!r}"}
    question_id = args.get("question_id")
    if question_id is not None and not isinstance(question_id, str):
        return {"error": "list_change 'question_id' must be a string"}
    try:
        signed_in = await signed_in_agent(request)
        if signed_in is None:
            return {"error": "list_change requires an agent sign-in"}
        canonical = signed_in
        store = _store(request)
        # The item must be on THIS agent's list: an id from another list is not
        # found here, so one agent cannot change another's item.
        existing = await store.get_item(item_id)
        if existing is None or existing["agent_id"] != canonical:
            return {"error": "not found"}
        # A question this agent did not ask is refused with the same answer as
        # one that does not exist (no existence oracle).
        if question_id is not None:
            owned = await _question_owned_by_agent(request, question_id, canonical)
            if not owned:
                return {"error": "not found"}
        updated = await store.change_item(
            item_id,
            by=canonical,
            base_version=base_version,
            state=state,
            proof=args.get("proof"),
            reason=args.get("reason"),
            text=args.get("text"),
            question_id=question_id,
        )
        # A call that changes nothing keeps the version and tells nobody.
        if updated["version"] != existing["version"]:
            await announce_agent_changes(request, canonical, [updated], "changed")
        updated = await _reopen_if_not_waiting(request, updated)
        return {"ok": True, "item": _slim(updated)}
    except ConflictError as exc:
        return {"error": "version conflict", "item": _slim(exc.item)}
    except ValueError as exc:
        return {"error": str(exc)}
    except KeyError:
        return {"error": "not found"}
    except Exception:  # noqa: BLE001
        logger.exception("list_change failed")
        return {"error": "list_change failed"}


async def execute_list_order(args: dict, request: Request) -> dict:
    """Reorder the items on the signed-in agent's own list (top first).

    The ids given go to the top; the rest follow in their present order.
    """
    args = args or {}
    err = _refuse_unknown("list_order", args)
    if err:
        return err
    items = args.get("items")
    if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
        return {"error": "list_order requires 'items': a list of item ids"}
    try:
        signed_in = await signed_in_agent(request)
        if signed_in is None:
            return {"error": "list_order requires an agent sign-in"}
        canonical = signed_in
        store = _store(request)
        # Read the current versions so the agent need not juggle them; the
        # reorder still carries each item's version (the store's version rule).
        current = {i["id"]: i for i in await store.list_items(agent_id=canonical)}
        given: set[str] = set()
        for item_id in items:
            if item_id not in current:
                # An id that is not on this agent's list is refused, not skipped.
                return {"error": f"item not on your list: {item_id}"}
            if item_id in given:
                return {"error": f"item listed twice: {item_id}"}
            given.add(item_id)
        order = items + [i for i in current if i not in given] if items else []
        # An item left out of the call is written only if its place changes.
        entries = [
            (item_id, position, canonical, current[item_id]["version"])
            for position, item_id in enumerate(order)
            if item_id in given or current[item_id]["position"] != position
        ]
        moved = await store.reorder_items(entries, agent_id=canonical)
        await announce_agent_changes(request, canonical, moved, "reordered")
        return {"ok": True, "items": [_slim(i) for i in moved]}
    except ConflictError as exc:
        return {"error": "version conflict", "item": _slim(exc.item)}
    except ValueError as exc:
        return {"error": str(exc)}
    except KeyError:
        return {"error": "not found"}
    except Exception:  # noqa: BLE001
        logger.exception("list_order failed")
        return {"error": "list_order failed"}
