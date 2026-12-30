"""A list item linked to a question the agent asked.

Used by the list tools and by the list routes, so that an item behaves the same
whichever way it was changed.
"""

from __future__ import annotations

import logging

from fastapi import Request

from tinyagentos.decision_events import reopen_asked_list_items

logger = logging.getLogger(__name__)


async def question_owned_by_agent(request: Request, question_id: str, canonical: str) -> bool:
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


async def reopen_if_not_waiting(request: Request, item: dict) -> dict:
    """*item* as it stands, set back to ``open`` if it asks a question that no
    longer waits: nothing would ever reopen it. Only this item, and only for a
    question its own agent asked: the answer must not tell whether somebody
    else's question still waits.

    Call this AFTER the write. An answer is recorded before its own reopen runs,
    so one that lands meanwhile is seen here or finds the written item there.
    The change is saved by then, so a failure here is logged and the saved item
    returned: an error would make the caller repeat a change that went through.
    """
    if item["state"] != "asks" or not item.get("question_id"):
        return item
    try:
        return await _reopened(request, item)
    except Exception:  # noqa: BLE001 - the change itself is saved
        logger.warning("list item %s: could not check its question", item["id"], exc_info=True)
        return item


async def _reopened(request: Request, item: dict) -> dict:
    if not await question_owned_by_agent(request, item["question_id"], item["agent_id"]):
        return item
    dstore = getattr(request.app.state, "decision_store", None)
    decision = await dstore.get(item["question_id"]) if dstore is not None else None
    if decision is None or decision.get("status") == "pending":
        return item
    await reopen_asked_list_items(request, decision, item_id=item["id"])
    return await request.app.state.agent_list_store.get_item(item["id"])
