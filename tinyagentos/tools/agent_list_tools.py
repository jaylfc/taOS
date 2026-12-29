"""The agent's OWN list, through the four MCP tools (tsk-2g3oow).

list_show, list_add, list_change and list_order act on the list of the agent
who is SIGNED IN. Identity comes from the credential, never from an argument:
no tool takes an agent name, and a made-up extra argument is REFUSED, not
ignored (care item 1). The store (``AgentListStore``, the same one the REST
routes use) enforces the rest: done needs proof, dropped needs a reason, and
every change carries the version it is based on, so a change made meanwhile is
refused, not overwritten (care items 3 and 4).

The old ``todo_`` tools (a person's own list, owner-based) stay exactly as
they are in :mod:`tinyagentos.tools.todo_tools`; nothing here touches them.
"""

from __future__ import annotations

import logging

from fastapi import Request

from tinyagentos.todo.agent_list_store import ConflictError

logger = logging.getLogger(__name__)

# The arguments each tool accepts. ``agent_name`` is injected by the dispatch
# layer (execute_skill) from the credential and is stripped before validation;
# anything else outside the fixed set is a made-up argument and is refused.
_ALLOWED = {
    "list_show": set(),
    "list_add": {"text", "asked"},
    "list_change": {"item_id", "state", "text", "proof", "reason", "base_version"},
    "list_order": {"items"},
}

# The states list_change may set (the store's full machine).
_STATES = ("open", "working", "asks", "done", "dropped")


def _refuse_unknown(tool: str, args: dict) -> dict | None:
    """Refuse any argument outside the tool's fixed set (care item 1).

    Returns an error dict when there is a made-up argument, else ``None``. A
    made-up argument is refused, not ignored: an agent that invents one is told
    so, instead of having it silently dropped.
    """
    extra = set(args) - _ALLOWED[tool]
    if extra:
        return {"error": f"{tool} does not take {', '.join(sorted(extra))}"}
    return None


async def _signed_in_canonical_id(request: Request) -> str | None:
    """The canonical id of the agent who is signed in, from the credential only.

    A bound local token carries its agent name (``request.state.agent_name``);
    a registry JWT carries its canonical id in the token. Either way the agent
    list is keyed by the CONFIGURED canonical id (``resolve_agent_record``), so
    the name resolves through the registry's canonical id and nothing else.
    ``None`` when the caller is not an agent or cannot be attributed.
    """
    from tinyagentos.auth_context import agent_bound_name, resolve_agent_record

    bound = agent_bound_name(request)
    if not bound:
        return None
    record = await resolve_agent_record(request, bound, canonical_first=True)
    if record is None:
        return None
    return record.get("canonical_id")


def _store(request: Request):
    store = getattr(request.app.state, "agent_list_store", None)
    if store is None:
        raise RuntimeError("agent_list_store not available")
    return store


def _slim(item: dict) -> dict:
    """The fields list_show returns: what an agent needs, nothing internal."""
    out = {
        "id": item["id"],
        "text": item["text"],
        "state": item["state"],
        "position": item["position"],
        "version": item["version"],
    }
    for field in ("proof", "reason", "question_id"):
        if item.get(field):
            out[field] = item[field]
    return out


async def execute_list_show(args: dict, request: Request) -> dict:
    """Show the items on the signed-in agent's own list."""
    args = args or {}
    err = _refuse_unknown("list_show", args)
    if err:
        return err
    try:
        canonical = await _signed_in_canonical_id(request)
        if canonical is None:
            return {"error": "list_show requires an agent sign-in"}
        items = await _store(request).list_items(agent_id=canonical)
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
    try:
        canonical = await _signed_in_canonical_id(request)
        if canonical is None:
            return {"error": "list_add requires an agent sign-in"}
        item = await _store(request).add_item(
            agent_id=canonical, text=text, asked=asked, added_by=canonical,
        )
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
    if not isinstance(base_version, int):
        return {"error": "list_change requires an integer 'base_version'"}
    state = args.get("state")
    if state is not None and state not in _STATES:
        return {"error": f"unknown state: {state!r}"}
    try:
        canonical = await _signed_in_canonical_id(request)
        if canonical is None:
            return {"error": "list_change requires an agent sign-in"}
        store = _store(request)
        # The item must be on THIS agent's list: an id from another list is not
        # found here, so one agent cannot change another's item.
        existing = await store.get_item(item_id)
        if existing is None or existing["agent_id"] != canonical:
            return {"error": "not found"}
        updated = await store.change_item(
            item_id,
            by=canonical,
            base_version=base_version,
            state=state,
            proof=args.get("proof"),
            reason=args.get("reason"),
            text=args.get("text"),
        )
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
    """Reorder the items on the signed-in agent's own list (top first)."""
    args = args or {}
    err = _refuse_unknown("list_order", args)
    if err:
        return err
    items = args.get("items")
    if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
        return {"error": "list_order requires 'items': a list of item ids"}
    try:
        canonical = await _signed_in_canonical_id(request)
        if canonical is None:
            return {"error": "list_order requires an agent sign-in"}
        store = _store(request)
        # Read the current versions so the agent need not juggle them; the
        # reorder still carries each item's version (the store's version rule).
        current = {i["id"]: i for i in await store.list_items(agent_id=canonical)}
        entries = []
        for position, item_id in enumerate(items):
            item = current.get(item_id)
            if item is None:
                # An id that is not on this agent's list is refused, not skipped.
                return {"error": f"item not on your list: {item_id}"}
            entries.append((item_id, position, canonical, item["version"]))
        moved = await store.reorder_items(entries, agent_id=canonical)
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
