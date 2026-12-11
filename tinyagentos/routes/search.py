from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request

from tinyagentos.session_turns import stamp_turn

router = APIRouter()
logger = logging.getLogger(__name__)


async def _capture_search_query(
    user_memory, query: str, user_id: str, session_turns=None,
) -> None:
    """Fire-and-forget search capture. Never raises.

    Searches are one session per user (``search:<user_id>``); each capture is a
    turn in it, owned by that user.
    """
    if not user_memory or not query:
        return
    try:
        settings = await user_memory.get_settings(user_id)
        if not settings.get("capture_searches"):
            return
        fields = await stamp_turn(
            session_turns, f"search:{user_id}", owner=user_id,
        )
        await user_memory.save_chunk(
            user_id,
            content=query,
            title=f"Search: {query[:50]}",
            collection="searches",
            metadata={"query": query, "source": "global_search", **fields},
        )
    except Exception as e:  # pragma: no cover
        logger.debug(f"search capture failed: {e}")


@router.get("/api/search")
async def global_search(request: Request, q: str = "", limit: int = 5):
    """Search across all platform data."""
    if not q or len(q) < 2:
        return {"results": [], "query": q}

    # Capture search into user memory (async, non-blocking)
    user_memory = getattr(request.app.state, "user_memory", None)
    if user_memory:
        uid = getattr(request.state, "user_id", None)
        if uid:
            asyncio.create_task(_capture_search_query(
                user_memory, q, str(uid),
                session_turns=getattr(request.app.state, "session_turns", None),
            ))
        else:
            logger.warning("search capture skipped: no authenticated user")

    query = q.lower()
    results = []

    # 1. Agents
    config = request.app.state.config
    for agent in config.agents:
        if query in agent.get("name", "").lower():
            results.append({
                "type": "agent",
                "title": agent["name"],
                "subtitle": f"Agent — {agent.get('status', 'configured')}",
                "url": f"/workspace/{agent['name']}",
            })

    # 2. Apps from catalog
    registry = request.app.state.registry
    for app in registry.list_available():
        if query in app.name.lower() or query in (app.description or "").lower():
            results.append({
                "type": "app",
                "title": app.name,
                "subtitle": f"App — {app.type}",
                "url": "/store",
            })
            if len(results) >= limit * 3:
                break

    # 3. Messages
    try:
        msg_store = request.app.state.agent_messages
        messages = await msg_store.search(q, limit=limit)
        for msg in messages:
            preview = msg["message"][:80] + ("..." if len(msg["message"]) > 80 else "")
            results.append({
                "type": "message",
                "title": f"{msg['from']} → {msg['to']}",
                "subtitle": preview,
                "url": f"/workspace/{msg['from']}/messages",
            })
    except Exception:
        pass

    # 4. Shared folders
    try:
        folders = await request.app.state.shared_folders.list_folders()
        for folder in folders:
            if query in folder.get("name", "").lower() or query in folder.get("description", "").lower():
                results.append({
                    "type": "folder",
                    "title": folder["name"],
                    "subtitle": f"Shared Folder — {folder.get('description', '')}",
                    "url": "/shared-folders",
                })
    except Exception:
        pass

    # Deduplicate and limit
    seen = set()
    unique = []
    for r in results:
        key = (r["type"], r["title"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
        if len(unique) >= limit * 2:
            break

    return {"results": unique[:limit * 2], "query": q, "total": len(unique)}


@router.get("/api/search/messages")
async def search_messages(request: Request, q: str = "", limit: int = 8):
    """Substring search over chat messages (taOS #140, tsk-lzlusg).

    Searches the conversations the caller is a member of, so a unified
    message search never leaks another conversation's content. Plain
    substring semantics (the #140 slice: messages + files, not FTS).
    """
    if not q or len(q) < 2:
        return {"results": [], "query": q}
    user = getattr(request.state, "user_id", None)
    if user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    chat_messages = getattr(request.app.state, "chat_messages", None)
    chat_channels = getattr(request.app.state, "chat_channels", None)
    if chat_messages is None or chat_channels is None:
        return {"results": [], "query": q}
    channels = await chat_channels.list_channels(member_id=user)
    results = []
    for channel in channels:
        cid = str(channel.get("id", ""))
        if not cid:
            continue
        try:
            found = await chat_messages.search(cid, q, limit=max(limit, 8))
        except Exception:
            continue
        for m in found:
            m["channel_name"] = channel.get("name", "")
            results.append(m)
    results.sort(key=lambda m: str(m.get("created_at", "")), reverse=True)
    return {"results": results[:limit], "query": q}


@router.get("/api/search/files")
async def search_files(request: Request, q: str = "", limit: int = 8):
    """Substring search over library item titles (taOS #140, tsk-lzlusg).

    Queries the library index by title substring. Plain substring
    semantics (the #140 slice); the source document body is not indexed.
    """
    if not q or len(q) < 2:
        return {"results": [], "query": q}
    if getattr(request.state, "user_id", None) is None:
        raise HTTPException(status_code=401, detail="authentication required")
    library_store = getattr(request.app.state, "library_store", None)
    if library_store is None:
        return {"results": [], "query": q}
    needle = q.lower()
    try:
        items = await library_store.list_items(limit=500)
    except Exception:
        return {"results": [], "query": q}
    results = [
        it for it in items
        if needle in str(it.get("title", "")).lower()
    ]
    return {"results": results[:limit], "query": q}
