from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response

from tinyagentos.auth_context import (
    CurrentUser,
    agent_bound_name,
    current_user,
    is_host_caller,
    require_agent_owner_or_admin,
    resolve_agent_owner,
)
from tinyagentos.chat.channel_store import NOTIFICATION_LEVELS
from tinyagentos.chat.message_store import mentions_user
from tinyagentos.chat.reactions import maybe_trigger_semantic
from tinyagentos.device_auth import current_user_or_device
from tinyagentos.session_turns import UNKNOWN, session_date, stamp_turn
from tinyagentos.turn_ingest import agent_shelves, enqueue_turn, role_for
from tinyagentos.user_memory import user_namespace

router = APIRouter()


def _resolve_chat_data_dir() -> Path:
    from tinyagentos.app import resolve_data_dir
    return resolve_data_dir()


def _bound_agent(request: Request) -> str | None:
    """Return the agent name bound to the presented local token, or None."""
    return getattr(request.state, "agent_name", None)


def _turn_owner(request: Request, user) -> str | None:
    """The authenticated principal behind a request, never the body.

    A bound agent token or registry agent identity is that agent; every other
    credential (browser session, device bearer, local token) is the user it
    resolves to.  ``author_id`` in the request body is not consulted, so a
    caller cannot claim another principal's turns.
    """
    agent = _bound_agent(request) or getattr(request.state, "agent_canonical_id", None)
    if agent:
        return str(agent)
    uid = getattr(user, "user_id", None)
    return str(uid) if uid else None


_SLASH_GROUP_GUARD_ERROR = (
    "slash commands in group channels must address an agent: "
    "use @<agent> /<cmd> or @all /<cmd>"
)


def _validate_slash_target(content: str, channel: dict | None) -> str | None:
    """Return an error message if a /cmd message is unaddressed in a non-DM,
    non-A2A group channel; otherwise None.

    Otherwise a framework slash command would broadcast to every agent in
    the channel, producing N different /help outputs and (in some
    frameworks) triggering destructive side effects like /clear on
    unaddressed agents. Applies to HTTP /api/chat/messages and the
    WS "message" branch -- the safety must not be transport-dependent (#268).
    """
    if not content.lstrip().startswith("/"):
        return None
    if not channel or channel.get("type") == "dm":
        return None
    if ((channel.get("settings") or {}).get("kind")) == "a2a":
        return None
    from tinyagentos.chat.mentions import parse_mentions
    members = list(channel.get("members") or [])
    mentions = parse_mentions(content, members)
    if mentions.explicit or mentions.all:
        return None
    return _SLASH_GROUP_GUARD_ERROR
logger = logging.getLogger(__name__)

_background_tasks: set[asyncio.Task] = set()


def _spawn_background(coro) -> asyncio.Task:
    """Schedule a fire-and-forget coroutine, retaining a reference so it
    cannot be GC'd before completion (RUF006)."""
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


async def _capture_user_memory(
    user_memory,
    *,
    content: str,
    title: str,
    collection: str,
    metadata: dict,
    setting_key: str,
    user_id: str,
    session_fields: dict | None = None,
) -> None:
    """Fire-and-forget user memory capture. Never raises.

    ``session_fields`` (session_id, turn_index, session_date, turn_owner) are
    merged into the chunk metadata so the capture carries the same turn as the
    archive record of the same message.
    """
    if not user_memory or not content:
        return
    try:
        settings = await user_memory.get_settings(user_id)
        if not settings.get(setting_key):
            return
        await user_memory.save_chunk(
            user_id,
            content=content,
            title=title,
            collection=collection,
            metadata={**metadata, **(session_fields or {})},
        )
    except Exception as e:  # pragma: no cover - capture is best-effort
        logger.debug(f"user memory capture failed: {e}")


async def _ingest_chat_turn(app, channel: dict | None, message: dict, fields: dict) -> None:
    """Queue one chat turn for taOSmd's ingest.  Never raises.

    Shelves: the own shelf of every agent in the channel (an agent only ever
    gets conversations it took part in), plus, for a person's own message, that
    person's user-memory shelf when they capture conversations.
    """
    try:
        shelves = agent_shelves(getattr(app.state, "config", None), channel)
        author_type = message.get("author_type")
        # The person is the authenticated principal recorded when the turn was
        # written (turn_owner), never the request-supplied author_id: a caller
        # cannot put a turn on another person's shelf.
        person = fields.get("turn_owner")
        user_memory = getattr(app.state, "user_memory", None)
        auth = getattr(app.state, "auth", None)
        if (author_type == "user" and user_memory and auth is not None
                and person and person != UNKNOWN and auth.get_user_by_id(str(person))):
            try:
                settings = await user_memory.get_settings(str(person))
            except Exception:
                logger.warning(
                    "person shelf skipped for turn %s: settings unreadable",
                    message.get("id"), exc_info=True)
                settings = {}
            if settings.get("capture_conversations"):
                shelves.append(user_namespace(str(person)))
        await enqueue_turn(
            getattr(app.state, "turn_ingest", None),
            turn_id=f"chat:{message.get('id')}" if message.get("id") else None,
            shelves=shelves,
            role=role_for(author_type),
            text=message.get("content") or "",
            fields=fields,
        )
    except Exception:
        logger.error("chat turn ingest queueing failed for %s", message.get("id"), exc_info=True)


async def _beads_on_chat_message(app, channel: dict, message: dict) -> None:
    """Best-effort hand-off to the Beads bridge. Never raises."""
    bridge = getattr(app.state, "beads_bridge", None)
    if bridge is None:
        return
    project_id = channel.get("project_id")
    if not project_id:
        return
    try:
        await bridge.on_chat_message(project_id, channel["id"], message)
    except Exception:
        logger.warning("beads on_chat_message failed", exc_info=True)


def _user_can_read_channel(channel: dict, user_id: str, is_admin: bool = False) -> bool:
    """Shared channel-read rule (taOStalk P1a): one implementation, two callers.

    ``caller_can_read_channel`` (request-based) and the background unread_tick
    fanout (user-id-based) both delegate here, so the membership and legacy-DM
    owner rules cannot drift between the HTTP path and the tick path.

    ``user_id`` may be ``None``/empty (an id-less caller): only admins and the
    legacy ``"user"`` member token pass for such callers.
    """
    if is_admin:
        return True
    members = [str(m) for m in (channel.get("members") or [])]
    if user_id is not None and str(user_id) in members:
        return True
    # An agent DM lists the literal "user" as a member; the agent's registry
    # owner is recorded on the channel (migrations/agent_dm_owner.py).
    owner = (channel.get("settings") or {}).get("owner_user_id")
    return bool(owner) and "user" in members and str(owner) == str(user_id)


async def _fan_out_unread_tick(app, channel_id: str, message: dict) -> None:
    """Emit lightweight unread_tick frames to BACKGROUND readers of *channel_id*.

    Background, best-effort: never raises into the message path. A user whose
    socket is JOINED to the channel already receives the message frame via the
    hub broadcast and is skipped; the tick exists for users who are connected
    but not joined (background sidebar channels), so their badges update live.
    A user who cannot read the channel (private channels) gets nothing, so the
    frame never leaks channel existence or content. ``mention`` is True when
    the new message @-mentions that user.

    The author of the message is skipped (their own post is not news to them),
    and so is anyone whose read cursor is already past the new message: the
    frame means "something newer than what you have read".
    """
    ch_store = getattr(app.state, "chat_channels", None)
    hub = getattr(app.state, "chat_hub", None)
    if ch_store is None or hub is None:
        return
    try:
        channel = await ch_store.get_channel(channel_id)
        if channel is None:
            return
        content = message.get("content") or ""
        created_at = float(message.get("created_at") or 0.0)
        author_id = str(message.get("author_id") or "")
        auth = getattr(app.state, "auth", None)
        joined = set(hub.channel_owner_ids(channel_id))
        for uid in hub.connected_user_ids():
            if uid in joined:
                continue  # joined sockets get the message frame itself
            if uid == author_id:
                continue
            is_admin = False
            username = ""
            if auth is not None:
                try:
                    profile = auth.get_user_by_id(uid)
                except Exception:
                    profile = None
                if profile:
                    is_admin = bool(profile.get("is_admin"))
                    username = profile.get("username", "")
            if not _user_can_read_channel(channel, uid, is_admin):
                continue
            last_read = await ch_store.get_last_read_at(uid, channel_id)
            if last_read >= created_at:
                continue  # already read past this message
            await hub.send_to_user(uid, {
                "type": "unread_tick",
                "channel_id": channel_id,
                "mention": mentions_user(content, uid, username),
            })
    except Exception:
        logger.debug("unread_tick fanout failed for %s", channel_id, exc_info=True)


@router.get("/api/docs/chat-guide")
async def get_chat_guide():
    from pathlib import Path as _Path
    guide = _Path(__file__).resolve().parent.parent.parent / "docs" / "chat-guide.md"
    if not guide.exists():
        return JSONResponse({"error": "guide not found"}, status_code=404)
    return JSONResponse({"markdown": guide.read_text(encoding="utf-8")})


@router.websocket("/ws/chat")
async def chat_ws(websocket: WebSocket):
    auth_mgr = websocket.app.state.auth
    token = websocket.cookies.get("taos_session", "")
    user_id = (
        auth_mgr.validate_session(
            token, user_agent=websocket.headers.get("user-agent", "")
        )
        if token
        else None
    )
    if user_id is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    hub = websocket.app.state.chat_hub
    hub.connect(websocket, user_id)
    try:
        while True:
            data = json.loads(await websocket.receive_text())
            msg_type = data.get("type")

            if msg_type == "join":
                hub.join(websocket, data["channel_id"])

            elif msg_type == "leave":
                hub.leave(websocket, data["channel_id"])

            elif msg_type == "message":
                msg_store = websocket.app.state.chat_messages
                ch_store = websocket.app.state.chat_channels
                _ws_channel = await ch_store.get_channel(data["channel_id"])
                _ws_guard_err = _validate_slash_target(data.get("content", ""), _ws_channel)
                if _ws_guard_err:
                    await websocket.send_text(json.dumps({
                        "type": "error",
                        "channel_id": data["channel_id"],
                        "error": _ws_guard_err,
                    }))
                    continue
                _ws_ttl = None
                if _ws_channel and _ws_channel.get("settings"):
                    _ws_ttl = _ws_channel["settings"].get("ephemeral_ttl_seconds")
                import time as _time
                _ws_expires_at = (_time.time() + _ws_ttl) if isinstance(_ws_ttl, (int, float)) and _ws_ttl > 0 else None
                # Allocate the turn before the write; the date is the message's
                # own created_at, set once it exists.
                _ws_turn = await stamp_turn(
                    websocket.app.state.session_turns, data["channel_id"],
                    owner=user_id,
                    seed=lambda: msg_store.count_messages(data["channel_id"]),
                )
                message = await msg_store.send_message(
                    channel_id=data["channel_id"],
                    author_id=user_id,
                    author_type="user",
                    content=data.get("content", ""),
                    content_type=data.get("content_type", "text"),
                    thread_id=data.get("thread_id"),
                    embeds=data.get("embeds"),
                    components=data.get("components"),
                    attachments=data.get("attachments"),
                    content_blocks=data.get("content_blocks"),
                    metadata=data.get("metadata"),
                    expires_at=_ws_expires_at,
                )
                _ws_turn["session_date"] = session_date(message.get("created_at"))
                await ch_store.update_last_message_at(data["channel_id"])
                await hub.broadcast(data["channel_id"], {"type": "message", "seq": hub.next_seq(), **message})
                # Per-user unread tick fanout (taOStalk P1a): background, never
                # blocks or fails the message path.
                _spawn_background(_fan_out_unread_tick(
                    websocket.app, data["channel_id"], message))

                router_svc = getattr(websocket.app.state, "agent_chat_router", None)
                if _ws_channel is not None:
                    if router_svc is not None:
                        router_svc.dispatch(message, _ws_channel)
                    _spawn_background(
                        _beads_on_chat_message(websocket.app, _ws_channel, message)
                    )

                _spawn_background(_ingest_chat_turn(
                    websocket.app, _ws_channel, message, dict(_ws_turn)))

                # Capture user message into user memory (async, non-blocking)
                user_memory = getattr(websocket.app.state, "user_memory", None)
                if user_memory:
                    asyncio.create_task(_capture_user_memory(
                        user_memory,
                        content=data.get("content", ""),
                        title=f"Message in {data['channel_id']}",
                        collection="conversations",
                        metadata={
                            "channel_id": data["channel_id"],
                            "message_id": message.get("id"),
                            "timestamp": message.get("created_at"),
                        },
                        setting_key="capture_conversations",
                        user_id=user_id,
                        session_fields=_ws_turn,
                    ))

            elif msg_type == "typing":
                hub.set_typing(data["channel_id"], user_id)
                await hub.broadcast(data["channel_id"], {
                    "type": "typing",
                    "seq": hub.next_seq(),
                    "channel_id": data["channel_id"],
                    "user_id": user_id,
                    "user_type": "user",
                })

            elif msg_type == "reaction":
                msg_store = websocket.app.state.chat_messages
                if data.get("action") == "remove":
                    await msg_store.remove_reaction(data["message_id"], data["emoji"], user_id)
                else:
                    await msg_store.add_reaction(data["message_id"], data["emoji"], user_id)
                msg = await msg_store.get_message(data["message_id"])
                if msg:
                    await hub.broadcast(msg["channel_id"], {
                        "type": "reaction_update",
                        "seq": hub.next_seq(),
                        "message_id": data["message_id"],
                        "reactions": msg["reactions"],
                    })

            elif msg_type == "edit":
                msg_store = websocket.app.state.chat_messages
                edit_msg_id = data.get("message_id")
                edit_content = data.get("content")
                if not edit_msg_id or not isinstance(edit_content, str):
                    continue
                msg = await msg_store.get_message(edit_msg_id)
                if msg is None or msg.get("deleted_at"):
                    continue
                if msg["author_id"] != user_id:
                    continue
                # Only truncate subsequent messages in DM channels --
                # editing in a multi-human group must not delete other
                # people's messages.  The agent is only re-triggered in
                # DM channels for the same reason.
                ch_store = websocket.app.state.chat_channels
                channel = await ch_store.get_channel(msg["channel_id"])
                channel_type = channel.get("type") if channel else None
                updated, truncated_ids = await msg_store.edit_and_truncate_branch(
                    edit_msg_id, edit_content,
                    channel_type=channel_type,
                    thread_id=msg.get("thread_id"),
                )
                if updated:
                    await hub.broadcast(updated["channel_id"], {
                        "type": "message_edit",
                        "seq": hub.next_seq(),
                        "message_id": edit_msg_id,
                        "content": edit_content,
                        "edited_at": updated["edited_at"],
                    })
                    for tid in truncated_ids:
                        await hub.broadcast(msg["channel_id"], {
                            "type": "message_delete",
                            "seq": hub.next_seq(),
                            "message_id": tid,
                            "channel_id": msg["channel_id"],
                        })
                    # Re-trigger the agent only in DM channels.
                    if channel_type == "dm":
                        router_svc = getattr(
                            websocket.app.state, "agent_chat_router", None,
                        )
                        if router_svc is not None and channel is not None:
                            router_svc.dispatch(updated, channel)

            elif msg_type == "delete":
                msg_store = websocket.app.state.chat_messages
                msg = await msg_store.get_message(data["message_id"])
                if msg:
                    channel_id = msg["channel_id"]
                    await msg_store.delete_message(data["message_id"])
                    await hub.broadcast(channel_id, {
                        "type": "message_delete",
                        "seq": hub.next_seq(),
                        "message_id": data["message_id"],
                        "channel_id": channel_id,
                    })

            elif msg_type == "mark_read":
                ch_store = websocket.app.state.chat_channels
                await ch_store.update_read_position(user_id, data["channel_id"], data["message_id"])

            elif msg_type == "component_action":
                await hub.broadcast(data.get("channel_id", ""), {
                    "type": "component_action",
                    "seq": hub.next_seq(),
                    "message_id": data["message_id"],
                    "action": data["action"],
                    "value": data.get("value"),
                    "user_id": user_id,
                })

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"Chat WS error: {e}")
    finally:
        hub.disconnect(websocket, user_id)


@router.post("/api/chat/messages")
async def post_message(request: Request, user: CurrentUser = Depends(current_user_or_device)):
    """Send a message via HTTP (used by agents and the agent-bridge)."""
    body = await request.json()

    # Device bearer authorization: for device bearers, the author is the device's user
    # and must not be settable from the request body (client contract).
    # Also, the device bearer must be a member of the channel.
    is_device = getattr(request.state, "_device", None) is not None
    if is_device:
        body["author_id"] = user.user_id
        body["author_type"] = "user"

        channel_id = body["channel_id"]
        ch_store = request.app.state.chat_channels
        channel = await ch_store.get_channel(channel_id)
        if not channel:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Channel not found")

        members = channel.get("members") or []
        user_id_str = str(user.user_id)
        if user_id_str not in members:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="Not a member of this channel")

    agent = _bound_agent(request)
    if agent:
        body["author_id"] = agent
        body["author_type"] = "agent"

    # Session user (neither device bearer nor bound agent) via a browser session:
    # force author_type="user" and validate author_id. Accept only missing,
    # "user", or the caller's user_id. Every other caller (host local token,
    # loopback, registry JWT variants) keeps today's dev behaviour: the body
    # author is stored as sent.
    elif getattr(request.state, "via", None) == "session":
        allowed_author_ids = {"user", str(user.user_id)}
        author_id = body.get("author_id")
        if author_id is not None and not isinstance(author_id, str):
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail={"error": "author_id must be the caller"})
        if author_id is not None and author_id not in allowed_author_ids:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail={"error": "author_id must be the caller"})
        # Store the caller's user id for both a missing author_id and the literal
        # "user" (the desktop SPA sends "user"), so edit/delete ownership checks,
        # which compare against the session user's id, match the sender.
        body["author_id"] = str(user.user_id)
        body["author_type"] = "user"
    
    msg_store = request.app.state.chat_messages
    ch_store = request.app.state.chat_channels
    hub = request.app.state.chat_hub

    channel_id = body["channel_id"]
    content = body.get("content") or ""

    if content.startswith("/help"):
        from tinyagentos.chat.help import handle_help
        args = content[len("/help"):].lstrip()
        system_text = handle_help(args)
        sys_msg = await msg_store.send_message(
            channel_id=channel_id,
            author_id="system",
            author_type="system",
            content=system_text,
            content_type="text",
            state="complete",
            metadata=None,
        )
        await ch_store.update_last_message_at(channel_id)
        await hub.broadcast(
            channel_id,
            {"type": "message", "seq": hub.next_seq(), **sys_msg},
        )
        return JSONResponse(
            {"ok": True, "handled": "help", "system_message": sys_msg},
            status_code=200,
        )

    err = _validate_slash_target(content, await ch_store.get_channel(channel_id))
    if err:
        return JSONResponse({"error": err}, status_code=400)

    attachments = (body or {}).get("attachments") or []
    if not isinstance(attachments, list):
        return JSONResponse({"error": "attachments must be a list"}, status_code=400)
    if len(attachments) > 10:
        return JSONResponse({"error": "max 10 attachments per message"}, status_code=400)
    data_dir = Path(getattr(request.app.state, "data_dir", _resolve_chat_data_dir()))
    chat_files = data_dir / "chat-files"
    for att in attachments:
        if not isinstance(att, dict):
            return JSONResponse({"error": "each attachment must be a dict"}, status_code=400)
        url = att.get("url", "")
        if not url.startswith("/api/chat/files/"):
            return JSONResponse(
                {"error": "attachment url must be served from /api/chat/files/"},
                status_code=400,
            )
        stored_name = url.rsplit("/", 1)[-1]
        if not (chat_files / stored_name).exists():
            return JSONResponse(
                {"error": f"attachment file not found: {stored_name}"},
                status_code=400,
            )

    _http_channel = await ch_store.get_channel(channel_id)
    _http_ttl = None
    if _http_channel and _http_channel.get("settings"):
        _http_ttl = _http_channel["settings"].get("ephemeral_ttl_seconds")
    import time as _time
    _http_expires_at = (_time.time() + _http_ttl) if isinstance(_http_ttl, (int, float)) and _http_ttl > 0 else None

    # Allocate the turn once, before the write; the user-memory capture and the
    # archive record below both carry it.
    _http_turn = await stamp_turn(
        request.app.state.session_turns, channel_id,
        owner=_turn_owner(request, user),
        seed=lambda: msg_store.count_messages(channel_id),
    )
    message = await msg_store.send_message(
        channel_id=channel_id,
        author_id=body["author_id"],
        author_type=body.get("author_type", "agent"),
        content=content,
        content_type=body.get("content_type", "text"),
        thread_id=body.get("thread_id"),
        embeds=body.get("embeds"),
        components=body.get("components"),
        attachments=attachments,
        content_blocks=body.get("content_blocks"),
        metadata=body.get("metadata"),
        state=body.get("state", "complete"),
        expires_at=_http_expires_at,
    )
    _http_turn["session_date"] = session_date(message.get("created_at"))
    await ch_store.update_last_message_at(channel_id)
    await hub.broadcast(channel_id, {"type": "message", "seq": hub.next_seq(), **message})
    # Per-user unread tick fanout (taOStalk P1a): background, never blocks or
    # fails the message path.
    _spawn_background(_fan_out_unread_tick(request.app, channel_id, message))

    _spawn_background(_ingest_chat_turn(
        request.app, _http_channel, message, dict(_http_turn)))

    # Capture user messages into user memory (skip agent messages)
    if body.get("author_type", "agent") == "user":
        user_memory = getattr(request.app.state, "user_memory", None)
        if user_memory:
            asyncio.create_task(_capture_user_memory(
                user_memory,
                content=content,
                title=f"Message in {channel_id}",
                collection="conversations",
                metadata={
                    "channel_id": channel_id,
                    "message_id": message.get("id"),
                    "timestamp": message.get("created_at"),
                },
                setting_key="capture_conversations",
                user_id=str(user.user_id),
                session_fields=_http_turn,
            ))

    # Auto-archive every message for the zero-loss layer
    archive = getattr(request.app.state, "archive", None)
    if archive:
        try:
            await archive.record(
                "conversation",
                {
                    "content": content,
                    "channel_id": channel_id,
                    "message_id": message.get("id"),
                    "author_id": body["author_id"],
                    "author_type": body.get("author_type", "agent"),
                    **_http_turn,
                },
                agent_name=body["author_id"] if body.get("author_type") == "agent" else None,
                summary=content[:100],
            )
        except Exception:
            pass  # Never block chat for archive failures

    router_svc = getattr(request.app.state, "agent_chat_router", None)
    if _http_channel is not None:
        if router_svc is not None:
            router_svc.dispatch(message, _http_channel)
        _spawn_background(
            _beads_on_chat_message(request.app, _http_channel, message)
        )

    return message


@router.post("/api/chat/messages/{message_id}/delta")
async def post_message_delta(request: Request, message_id: str):
    """Stream a token delta for an agent response. Used by framework adapters."""
    body = await request.json()
    agent = _bound_agent(request)
    if agent:
        msg_store = request.app.state.chat_messages
        msg = await msg_store.get_message(message_id)
        if msg is None or msg.get("author_type") != "agent" or msg.get("author_id") != agent:
            return JSONResponse({"error": "forbidden: not the author"}, status_code=403)
        body_channel_id = body.get("channel_id", "")
        if body_channel_id and body_channel_id != msg.get("channel_id"):
            return JSONResponse({"error": "forbidden: wrong channel"}, status_code=403)
    hub = request.app.state.chat_hub
    if agent:
        channel_id = msg.get("channel_id")
    else:
        channel_id = body.get("channel_id", "")
    await hub.broadcast(channel_id, {
        "type": "message_delta",
        "seq": hub.next_seq(),
        "message_id": message_id,
        "channel_id": channel_id,
        "delta": body.get("delta", ""),
    })
    return {"status": "sent"}


@router.post("/api/chat/messages/{message_id}/state")
async def update_message_state(request: Request, message_id: str):
    """Update message state (pending/streaming/complete/error)."""
    body = await request.json()
    agent = _bound_agent(request)
    if agent:
        msg_store = request.app.state.chat_messages
        msg = await msg_store.get_message(message_id)
        if msg is None or msg.get("author_type") != "agent" or msg.get("author_id") != agent:
            return JSONResponse({"error": "forbidden: not the author"}, status_code=403)
    msg_store = request.app.state.chat_messages
    hub = request.app.state.chat_hub
    await msg_store.update_state(message_id, body["state"])
    msg = await msg_store.get_message(message_id)
    if msg:
        await hub.broadcast(msg["channel_id"], {
            "type": "message_state",
            "seq": hub.next_seq(),
            "message_id": message_id,
            "state": body["state"],
        })
    return {"status": "updated"}


# ── Channel CRUD ──────────────────────────────────────────────────────────────

def caller_can_read_channel(request: Request, channel: dict) -> bool:
    """True for an admin, the host local token, or a listed channel member.

    Membership compares ``str(user_id)`` against ``channel['members']``, the
    same comparison post_message uses for device bearers. The user/member/owner
    portion delegates to ``_user_can_read_channel``, so the HTTP path and the
    background unread_tick fanout share ONE rule and cannot drift.
    """
    if getattr(request.state, "is_admin", False):
        return True
    if getattr(request.state, "via", None) == "local_token":
        return True
    members = channel.get("members") or []
    bound = getattr(request.state, "agent_name", None)
    if bound and getattr(request.state, "via", None) == "agent_token":
        # A per-agent token reads only the channels its own agent is a member of.
        return str(bound) in [str(m) for m in members]
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return False
    return _user_can_read_channel(channel, uid)


def channel_read_denied(request: Request, channel: dict) -> JSONResponse | None:
    """A 403 response when the caller may not read *channel*, else None."""
    if caller_can_read_channel(request, channel):
        return None
    return JSONResponse({"error": "forbidden: not a member"}, status_code=403)


# ── Agent conversation sessions (#2123) ─────────────────────────────
#
# A conversation session with an agent is a DM channel between one
# person and that agent. Deploy/import creates the first one; "New
# chat" creates additional ones. Nothing here talks to the agent:
# starting a fresh conversation is a pure controller operation, so it
# works even when the agent cannot reply (the stuck-conversation
# case). Previous sessions are kept, never discarded. Replies still
# route back to the channel the user wrote in, via the bridge's
# trace -> origin-channel lookup in bridge_session.record_reply.
#
# Sessions belong to a person: the channel's human member is the
# creator's own user id (the literal "user" is only the fallback for
# the id-less legacy owner session, whose DM member id it has always
# been). Listing shows the caller their own sessions; creating or
# listing requires a person's session (never an agent or service
# token) and, for non-admins, ownership of the agent per the registry
# attribution used by require_agent_owner_or_admin, or an accepted
# share recorded for the agent.

def _find_config_agent(request: Request, slug: str) -> dict | None:
    config = getattr(request.app.state, "config", None)
    agents = getattr(config, "agents", None) or []
    return next((a for a in agents if a.get("name") == slug), None)


def _caller_human_id(request: Request) -> str:
    uid = getattr(request.state, "user_id", None)
    return str(uid) if uid else "user"


def _chat_caller_id(request: Request) -> str:
    """The caller's user id for per-user read state (taOStalk P1a).

    get_unread/mark_read used the hardcoded literal "user" for every caller,
    so all users shared one read cursor. This returns the authenticated
    caller's own id (the same signal rewind_read_cursor_endpoint reads), and
    falls back to "user" only when no user id is present: auth disabled
    (no accounts yet) or an id-less legacy caller.
    """
    uid = getattr(request.state, "user_id", None)
    return str(uid) if uid else "user"


def _conversation_human_ids(request: Request) -> set[str]:
    """Member ids that count as *this caller* on a DM channel.

    Always the caller's own id. For an admin or the host caller, the
    legacy literal "user" also counts: deploy/import-created sessions
    carry it, and they belong to the install owner.
    """
    ids = {_caller_human_id(request)}
    if getattr(request.state, "is_admin", False) or is_host_caller(request):
        ids.add("user")
    return ids


def _require_person_caller(request: Request) -> JSONResponse | None:
    """403 unless the caller is a person (or the host owner token).

    Agent-bound tokens and registry JWTs are not people: a session is
    a person's conversation, and letting an agent mint or enumerate
    them would invert the relationship the feature exists for.
    """
    if agent_bound_name(request):
        return JSONResponse(
            {"error": "agent tokens cannot manage conversation sessions"},
            status_code=403,
        )
    via = getattr(request.state, "via", None) or ""
    if via.startswith("registry_jwt"):
        return JSONResponse(
            {"error": "agent tokens cannot manage conversation sessions"},
            status_code=403,
        )
    if (
        getattr(request.state, "user_id", None)
        or getattr(request.state, "is_admin", False)
        or is_host_caller(request)
        or via in ("session", "device_bearer", "local_token", "loopback")
    ):
        return None
    return JSONResponse(
        {"error": "a signed-in person is required"}, status_code=403,
    )


async def _require_agent_access(
    request: Request, slug: str,
) -> JSONResponse | None:
    """403 unless the caller may open conversations with *slug*.

    Admins and the host caller may; a member must own the agent (per
    the registry attribution in resolve_agent_owner) or hold an
    accepted share for it. An agent the registry cannot attribute is
    nobody's, matching require_agent_owner_or_admin's fail-closed
    rule for non-admins.
    """
    if getattr(request.state, "is_admin", False) or is_host_caller(request):
        return None
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    owner = await resolve_agent_owner(request, slug)
    if owner is not None and str(owner) == str(uid):
        return None
    shares = getattr(request.app.state, "user_shares", None)
    if shares is not None:
        try:
            if await shares.user_can_access("agent", slug, str(uid)):
                return None
        except Exception:
            pass
    return JSONResponse({"error": "forbidden"}, status_code=403)


def _serialize_conversation(channel: dict, agent: dict, title: str | None) -> dict:
    settings = channel.get("settings") or {}
    return {
        "id": channel["id"],
        "agent": agent["name"],
        "title": title or "New conversation",
        # The model this session started under (stamped at creation);
        # unstamped legacy sessions report the agent's current model.
        "model": settings.get("model") or agent.get("model"),
        "created_at": channel.get("created_at"),
        "last_message_at": channel.get("last_message_at"),
    }


async def _agent_conversations(request: Request, agent: dict) -> list[dict]:
    slug = agent["name"]
    human_ids = _conversation_human_ids(request)
    ch_store = request.app.state.chat_channels
    channels = await ch_store.list_channels(member_id=slug)
    convs = [
        c for c in channels
        if c.get("type") == "dm"
        and bool(set(c.get("members") or []) & human_ids)
        and caller_can_read_channel(request, c)
    ]
    titles: dict[str, dict] = {}
    if convs:
        msg_store = request.app.state.chat_messages
        titles = await msg_store.first_user_previews([c["id"] for c in convs])
    out = [
        _serialize_conversation(c, agent, (titles.get(c["id"]) or {}).get("text"))
        for c in convs
    ]
    out.sort(
        key=lambda c: c["last_message_at"] or c["created_at"] or 0,
        reverse=True,
    )
    return out


@router.get("/api/chat/agents/{slug}/conversations")
async def list_agent_conversations(request: Request, slug: str):
    agent = _find_config_agent(request, slug)
    if agent is None:
        return JSONResponse({"error": "agent not found"}, status_code=404)
    denied = _require_person_caller(request) or await _require_agent_access(
        request, slug)
    if denied:
        return denied
    conversations = await _agent_conversations(request, agent)
    return {"conversations": conversations}


@router.post("/api/chat/agents/{slug}/conversations")
async def create_agent_conversation(request: Request, slug: str):
    agent = _find_config_agent(request, slug)
    if agent is None:
        return JSONResponse({"error": "agent not found"}, status_code=404)
    denied = _require_person_caller(request) or await _require_agent_access(
        request, slug)
    if denied:
        return denied
    # Optional body: {"project_id": "..."} when the caller is a
    # project-scoped window, so the new session belongs to that
    # project's channel list instead of vanishing from it.
    project_id = ""
    try:
        body = await request.json()
    except Exception:
        body = None
    if isinstance(body, dict):
        project_id = str(body.get("project_id") or "")
    ch_store = request.app.state.chat_channels
    settings: dict = {}
    if agent.get("model"):
        # Stamp the model this session starts under, so a session left
        # on a stale/broken model is visible as such in the selector.
        settings["model"] = agent["model"]
    display_name = agent.get("display_name") or slug
    human = _caller_human_id(request)
    channel = await ch_store.create_channel(
        name=display_name,
        type="dm",
        created_by=human,
        members=[human, slug],
        description=f"Direct messages with {display_name}",
        settings=settings,
        project_id=project_id,
    )
    return {"conversation": _serialize_conversation(channel, agent, None)}


# ── Per-agent chat sessions (taOStalk) ──────────────────────────────
# An agent's DM becomes a list of sessions (each a thread with that
# agent). Reuses the same DM-channel backing as conversations; adds
# title, last-message preview, model/framework badge and an optional
# harness_session_id for frameworks that support resume.

def _serialize_session(channel: dict, agent: dict, title_override: str | None, preview_text: str | None) -> dict:
    settings = channel.get("settings") or {}
    title = title_override or settings.get("title")
    if not title:
        title = "New session"
    return {
        "id": channel["id"],
        "agent": agent["name"],
        "title": title,
        "last_message_preview": preview_text,
        "updated_at": channel.get("last_message_at") or channel.get("created_at"),
        "model": settings.get("model") or agent.get("model"),
        "framework": agent.get("framework"),
        "harness_session_id": settings.get("harness_session_id"),
        "created_at": channel.get("created_at"),
        "last_message_at": channel.get("last_message_at"),
    }


async def _agent_sessions(request: Request, agent: dict) -> list[dict]:
    slug = agent["name"]
    human_ids = _conversation_human_ids(request)
    ch_store = request.app.state.chat_channels
    channels = await ch_store.list_channels(member_id=slug)
    convs = [
        c for c in channels
        if c.get("type") == "dm"
        and bool(set(c.get("members") or []) & human_ids)
        and caller_can_read_channel(request, c)
    ]
    titles: dict[str, dict] = {}
    previews: dict[str, dict] = {}
    if convs:
        msg_store = request.app.state.chat_messages
        titles = await msg_store.first_user_previews([c["id"] for c in convs])
        previews = await msg_store.latest_previews([c["id"] for c in convs])
    out = []
    for c in convs:
        settings = c.get("settings") or {}
        title = settings.get("title")
        if not title:
            t = titles.get(c["id"])
            if t and t.get("text"):
                title = t["text"]
        preview_text = None
        p = previews.get(c["id"])
        if p:
            preview_text = p.get("text")
        out.append(_serialize_session(c, agent, title, preview_text))
    out.sort(key=lambda s: s["updated_at"] or 0, reverse=True)
    return out


@router.get("/api/chat/agents/{agent_id}/sessions")
async def list_agent_sessions(request: Request, agent_id: str):
    agent = _find_config_agent(request, agent_id)
    if agent is None:
        return JSONResponse({"error": "agent not found"}, status_code=404)
    denied = _require_person_caller(request) or await _require_agent_access(
        request, agent_id)
    if denied:
        return denied
    sessions = await _agent_sessions(request, agent)
    return {"sessions": sessions, "conversations": sessions}


@router.post("/api/chat/agents/{agent_id}/sessions")
async def create_agent_session(request: Request, agent_id: str):
    agent = _find_config_agent(request, agent_id)
    if agent is None:
        return JSONResponse({"error": "agent not found"}, status_code=404)
    denied = _require_person_caller(request) or await _require_agent_access(
        request, agent_id)
    if denied:
        return denied
    body = None
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        body = {}
    title = body.get("title")
    if not isinstance(title, str):
        title = None
    harness_session_id = body.get("harness_session_id")
    if not isinstance(harness_session_id, str):
        harness_session_id = None
    project_id = str(body.get("project_id") or "")
    ch_store = request.app.state.chat_channels
    settings: dict = {}
    if agent.get("model"):
        settings["model"] = agent["model"]
    if title:
        settings["title"] = title
    if harness_session_id:
        settings["harness_session_id"] = harness_session_id
    display_name = agent.get("display_name") or agent_id
    human = _caller_human_id(request)
    channel = await ch_store.create_channel(
        name=display_name,
        type="dm",
        created_by=human,
        members=[human, agent["name"]],
        description=f"Direct messages with {display_name}",
        settings=settings,
        project_id=project_id,
    )
    msg_store = request.app.state.chat_messages
    previews = await msg_store.latest_previews([channel["id"]])
    preview_text = None
    p = previews.get(channel["id"])
    if p:
        preview_text = p.get("text")
    session = _serialize_session(channel, agent, title, preview_text)
    if title is None:
        session["title"] = "New session"
    return {"session": session, "conversation": session}


@router.patch("/api/chat/agents/{agent_id}/sessions/{session_id}")
async def update_agent_session(request: Request, agent_id: str, session_id: str):
    agent = _find_config_agent(request, agent_id)
    if agent is None:
        return JSONResponse({"error": "agent not found"}, status_code=404)
    denied = _require_person_caller(request) or await _require_agent_access(
        request, agent_id)
    if denied:
        return denied
    ch_store = request.app.state.chat_channels
    channel = await ch_store.get_channel(session_id)
    if not channel:
        return JSONResponse({"error": "session not found"}, status_code=404)
    members = channel.get("members") or []
    if channel.get("type") != "dm" or agent["name"] not in members:
        return JSONResponse({"error": "session not found"}, status_code=404)
    denied2 = channel_read_denied(request, channel)
    if denied2:
        return denied2
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    settings = dict(channel.get("settings") or {})
    if "title" in body and isinstance(body["title"], str):
        settings["title"] = body["title"]
    if "name" in body and isinstance(body["name"], str):
        settings["title"] = body["name"]
    if "harness_session_id" in body:
        val = body["harness_session_id"]
        if val is None:
            settings.pop("harness_session_id", None)
        elif isinstance(val, str):
            settings["harness_session_id"] = val
    await ch_store.set_settings(session_id, settings)
    # set_settings merges? Actually set_settings merges updates into current, but we passed full? It merges updates dict into stored. We built settings from channel snapshot, then set_settings merges, causing duplicates but okay. Better use update_channel settings replace.
    channel = await ch_store.get_channel(session_id)
    msg_store = request.app.state.chat_messages
    titles = await msg_store.first_user_previews([channel["id"]])
    previews = await msg_store.latest_previews([channel["id"]])
    title = (channel.get("settings") or {}).get("title")
    if not title:
        t = titles.get(channel["id"])
        if t and t.get("text"):
            title = t["text"]
    preview_text = None
    p = previews.get(channel["id"])
    if p:
        preview_text = p.get("text")
    session = _serialize_session(channel, agent, title, preview_text)
    return {"session": session, "conversation": session}


@router.get("/api/chat/channels")
async def list_channels(
    request: Request,
    member: str | None = None,
    archived: bool | None = None,
    project_id: str | None = None,
):
    ch_store = request.app.state.chat_channels
    channels = await ch_store.list_channels(member_id=member, archived=archived, project_id=project_id)
    channels = [c for c in channels if caller_can_read_channel(request, c)]
    if channels:
        msg_store = request.app.state.chat_messages
        previews = await msg_store.latest_previews([c["id"] for c in channels])
        for c in channels:
            p = previews.get(c["id"])
            if p:
                c["last_preview"] = p["text"]
                c["last_preview_author"] = p["author_id"]
    return {"channels": channels}


@router.get("/api/chat/channels/{channel_id}")
async def get_channel(request: Request, channel_id: str):
    ch_store = request.app.state.chat_channels
    channel = await ch_store.get_channel(channel_id)
    if not channel:
        return JSONResponse({"error": "Channel not found"}, status_code=404)
    denied = channel_read_denied(request, channel)
    if denied:
        return denied
    return channel


@router.get("/api/chat/channels/{channel_id}/messages")
async def get_channel_messages(
    request: Request, channel_id: str, limit: int = 50, before: float | None = None
):
    channel = await request.app.state.chat_channels.get_channel(channel_id)
    denied = channel_read_denied(request, channel or {})
    if denied:
        return denied
    msg_store = request.app.state.chat_messages
    messages = await msg_store.get_messages(channel_id, limit=limit, before=before)
    return {"messages": messages}


@router.get("/api/chat/messages/{message_id}")
async def get_message_by_id(message_id: str, request: Request):
    store = request.app.state.chat_messages
    msg = await store.get_message(message_id)
    if msg is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    channel = await request.app.state.chat_channels.get_channel(msg["channel_id"])
    denied = channel_read_denied(request, channel or {})
    if denied:
        return denied
    return JSONResponse(msg)


@router.get("/api/chat/channels/{channel_id}/threads/{parent_id}/messages")
async def get_thread_messages_endpoint(
    channel_id: str, parent_id: str, request: Request, limit: int = 20,
):
    channel = await request.app.state.chat_channels.get_channel(channel_id)
    denied = channel_read_denied(request, channel or {})
    if denied:
        return denied
    store = request.app.state.chat_messages
    msgs = await store.get_thread_messages(channel_id, parent_id, limit=min(limit, 100))
    return JSONResponse({"messages": msgs})


@router.get("/api/chat/channels/{channel_id}/threads")
async def get_channel_threads_endpoint(channel_id: str, request: Request):
    channel = await request.app.state.chat_channels.get_channel(channel_id)
    denied = channel_read_denied(request, channel or {})
    if denied:
        return denied
    store = request.app.state.chat_messages
    threads = await store.get_channel_threads(channel_id)
    return JSONResponse({"threads": threads})


@router.get("/api/chat/channels/{channel_id}/pins")
async def get_channel_pins(channel_id: str, request: Request):
    channel = await request.app.state.chat_channels.get_channel(channel_id)
    denied = channel_read_denied(request, channel or {})
    if denied:
        return denied
    store = request.app.state.chat_messages
    pins = await store.get_pins(channel_id)
    return JSONResponse({"pins": pins})


@router.post("/api/chat/messages/{message_id}/pin")
async def pin_message_endpoint(message_id: str, request: Request):
    msg_store = request.app.state.chat_messages
    msg = await msg_store.get_message(message_id)
    if msg is None or msg.get("deleted_at"):
        return JSONResponse({"error": "message not found"}, status_code=404)
    # Resolve caller id from session cookie
    auth = getattr(request.app.state, "auth", None)
    session_user = None
    if auth is not None:
        token = request.cookies.get("taos_session") or ""
        if token:
            session_user = auth.session_user(token, user_agent=request.headers.get("user-agent", ""))
    pinned_by = f"user:{session_user['id']}" if session_user else "user:unknown"
    try:
        await msg_store.pin_message(msg["channel_id"], message_id, pinned_by=pinned_by)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    # Clear pin_requested flag if it was set (agent had asked for a pin)
    meta = msg.get("metadata") or {}
    if meta.get("pin_requested"):
        meta.pop("pin_requested", None)
        await msg_store.set_metadata(message_id, meta)
    hub = request.app.state.chat_hub
    await hub.broadcast(msg["channel_id"], {
        "type": "pin", "seq": hub.next_seq(),
        "channel_id": msg["channel_id"], "message_id": message_id, "pinned_by": pinned_by,
    })
    return JSONResponse({"ok": True, "pinned_by": pinned_by})


@router.delete("/api/chat/messages/{message_id}/pin")
async def unpin_message_endpoint(message_id: str, request: Request):
    msg_store = request.app.state.chat_messages
    msg = await msg_store.get_message(message_id)
    if msg is None:
        return JSONResponse({"error": "message not found"}, status_code=404)
    ok = await msg_store.unpin_message(msg["channel_id"], message_id)
    if not ok:
        return JSONResponse({"error": "message not pinned"}, status_code=404)
    hub = request.app.state.chat_hub
    await hub.broadcast(msg["channel_id"], {
        "type": "unpin", "seq": hub.next_seq(),
        "channel_id": msg["channel_id"], "message_id": message_id,
    })
    return Response(status_code=204)


@router.patch("/api/chat/messages/{message_id}")
async def edit_message_endpoint(message_id: str, request: Request):
    body = await request.json()
    allowed = {"content"}
    if set(body.keys()) - allowed:
        return JSONResponse(
            {"error": "only 'content' may be edited"}, status_code=400,
        )
    if "content" not in body or not isinstance(body["content"], str):
        return JSONResponse({"error": "content required"}, status_code=400)
    msg_store = request.app.state.chat_messages
    msg = await msg_store.get_message(message_id)
    if msg is None or msg.get("deleted_at"):
        return JSONResponse({"error": "message not found"}, status_code=404)
    auth = getattr(request.app.state, "auth", None)
    session_user = None
    if auth is not None:
        token = request.cookies.get("taos_session") or ""
        if token:
            session_user = auth.session_user(token, user_agent=request.headers.get("user-agent", ""))
    caller_id = session_user["id"] if session_user else None
    if msg["author_id"] != caller_id:
        return JSONResponse({"error": "not the author"}, status_code=403)
    # Only truncate subsequent messages in DM channels -- editing in a
    # multi-human group must not delete other people's messages.  The
    # agent is only re-triggered in DM channels for the same reason.
    ch_store = request.app.state.chat_channels
    channel = await ch_store.get_channel(msg["channel_id"])
    channel_type = channel.get("type") if channel else None
    updated, truncated_ids = await msg_store.edit_and_truncate_branch(
        message_id, body["content"],
        channel_type=channel_type,
        thread_id=msg.get("thread_id"),
    )
    if not updated:
        return JSONResponse({"error": "message not found"}, status_code=404)
    hub = request.app.state.chat_hub
    seq = hub.next_seq()
    await hub.broadcast(msg["channel_id"], {
        "type": "message_edit", "seq": seq,
        "message_id": message_id,
        "content": updated["content"],
        "edited_at": updated["edited_at"],
    })
    for tid in truncated_ids:
        seq = hub.next_seq()
        await hub.broadcast(msg["channel_id"], {
            "type": "message_delete", "seq": seq,
            "channel_id": msg["channel_id"], "message_id": tid,
        })
    # Re-trigger the agent only in DM channels.
    if channel_type == "dm":
        router_svc = getattr(request.app.state, "agent_chat_router", None)
        if router_svc is not None and channel is not None:
            router_svc.dispatch(updated, channel)
    return JSONResponse(updated)


@router.patch("/api/chat/messages/{message_id}/agent-reply")
async def edit_agent_reply_endpoint(
    message_id: str, request: Request, user: CurrentUser = Depends(current_user),
):
    """Rewrite the last completed agent reply of a thread in place (#834).

    The stored content changes, so the next turn's context window carries
    the edited text. Nothing after it is truncated and the agent is not
    re-run. Any other message (an older agent reply, one still streaming,
    a rich reply with content blocks, or a non-agent message) is refused
    with 409.
    """
    body = await request.json()
    if not isinstance(body, dict) or set(body.keys()) - {"content"}:
        return JSONResponse(
            {"error": "only 'content' may be edited"}, status_code=400,
        )
    content = body.get("content")
    if not isinstance(content, str) or not content.strip():
        return JSONResponse({"error": "content required"}, status_code=400)
    msg_store = request.app.state.chat_messages
    msg = await msg_store.get_message(message_id)
    if msg is None or msg.get("deleted_at"):
        return JSONResponse({"error": "message not found"}, status_code=404)
    if msg.get("author_type") != "agent":
        return JSONResponse({"error": "not an agent reply"}, status_code=409)
    # A per-agent local token maps to the admin user, so the owner check
    # alone would let agent A rewrite agent B's reply.
    bound = _bound_agent(request)
    if bound and bound != msg["author_id"]:
        return JSONResponse({"error": "not your reply"}, status_code=403)
    await require_agent_owner_or_admin(request, user, msg["author_id"])
    # Recency, state and the no-content-blocks rule are checked in the same
    # UPDATE that writes, so a reply landing mid-request cannot slip past.
    # Rich replies render their content_blocks, not content, so a text edit
    # would change what the agent sees but not what the user sees.
    if not await msg_store.edit_last_agent_reply(message_id, content):
        return JSONResponse(
            {"error": "only the last completed agent reply can be edited"},
            status_code=409,
        )
    updated = await msg_store.get_message(message_id)
    hub = request.app.state.chat_hub
    await hub.broadcast(msg["channel_id"], {
        "type": "message_edit", "seq": hub.next_seq(),
        "message_id": message_id,
        "content": updated["content"],
        "edited_at": updated["edited_at"],
    })
    return JSONResponse(updated)


@router.delete("/api/chat/messages/{message_id}")
async def delete_message_endpoint(message_id: str, request: Request):
    msg_store = request.app.state.chat_messages
    msg = await msg_store.get_message(message_id)
    if msg is None:
        return JSONResponse({"error": "message not found"}, status_code=404)
    auth = getattr(request.app.state, "auth", None)
    session_user = None
    if auth is not None:
        token = request.cookies.get("taos_session") or ""
        if token:
            session_user = auth.session_user(token, user_agent=request.headers.get("user-agent", ""))
    caller_id = session_user["id"] if session_user else None
    if msg["author_id"] != caller_id:
        return JSONResponse({"error": "not the author"}, status_code=403)
    await msg_store.soft_delete_message(message_id)
    hub = request.app.state.chat_hub
    deleted = await msg_store.get_message(message_id)
    await hub.broadcast(msg["channel_id"], {
        "type": "message_delete", "seq": hub.next_seq(),
        "channel_id": msg["channel_id"], "message_id": message_id,
        "deleted_at": (deleted or {}).get("deleted_at"),
    })
    return Response(status_code=204)


# ── Search & unread ───────────────────────────────────────────────────────────

@router.get("/api/chat/search")
async def search_messages(
    request: Request, q: str = "", channel_id: str | None = None, limit: int = 20
):
    if not q or len(q) < 2:
        return {"results": [], "query": q}
    msg_store = request.app.state.chat_messages
    ch_store = request.app.state.chat_channels

    # Compute readable channel IDs first
    is_admin = getattr(request.state, "is_admin", False)
    is_local_token = getattr(request.state, "via", None) == "local_token"
    if is_admin or is_local_token:
        readable_channel_ids = None  # None means all channels
    elif getattr(request.state, "via", None) == "agent_token":
        member_channels = await ch_store.list_channels(member_id=str(request.state.agent_name))
        readable_channel_ids = [c["id"] for c in member_channels if caller_can_read_channel(request, c)]
    else:
        uid = getattr(request.state, "user_id", None)
        if uid is None:
            readable_channel_ids = []
        else:
            # caller_can_read_channel decides per channel (member, or the agent
            # DM's recorded owner), so filter the full list rather than a LIKE.
            all_channels = await ch_store.list_channels()
            readable_channel_ids = [c["id"] for c in all_channels if caller_can_read_channel(request, c)]

    # If a specific channel_id was requested, intersect with readable
    if channel_id is not None:
        if readable_channel_ids is None:
            readable_channel_ids = [channel_id]
        elif channel_id in readable_channel_ids:
            readable_channel_ids = [channel_id]
        else:
            readable_channel_ids = []

    # Early return if no readable channels
    if readable_channel_ids == []:
        return {"results": [], "query": q}

    results = await msg_store.search(q, channel_ids=readable_channel_ids, limit=limit)
    return {"results": results, "query": q}


@router.get("/api/chat/unread")
async def get_unread(request: Request):
    ch_store = request.app.state.chat_channels
    caller_id = _chat_caller_id(request)
    # Legacy channels created before per-user ids carry the literal "user"
    # member token; they belong to the install owner (or the DM's recorded
    # owner). Include them in the candidate set for id-bearing callers; the
    # caller_can_read_channel filter below decides who may actually see them.
    legacy = "" if caller_id == "user" else "user"
    counts = await ch_store.get_unread_counts(caller_id, legacy_member_id=legacy)
    visible: dict[str, int] = {}
    mentions: dict[str, int] = {}
    levels: dict[str, str] = {}
    username = ""
    auth = getattr(request.app.state, "auth", None)
    if auth is not None and caller_id != "user":
        try:
            profile = auth.get_user_by_id(caller_id)
        except Exception:
            profile = None
        if profile:
            username = profile.get("username", "")
    for cid, n in counts.items():
        ch = await ch_store.get_channel(cid)
        if not caller_can_read_channel(request, ch or {}):
            continue
        visible[cid] = n
        unread_msgs = await ch_store.messages_since(caller_id, cid)
        mention_count = sum(
            1 for m in unread_msgs if mentions_user(m.get("content") or "", caller_id, username)
        )
        if mention_count:
            mentions[cid] = mention_count
        levels[cid] = await ch_store.get_notification_level(caller_id, cid)
    return {"unread": visible, "mentions": mentions, "notification_levels": levels}


@router.get("/api/chat/channels/{channel_id}/notification-level")
async def get_notification_level(request: Request, channel_id: str):
    """Per-user notification level for a channel (taOStalk P1a); 'all' when unset."""
    ch_store = request.app.state.chat_channels
    ch = await ch_store.get_channel(channel_id)
    if ch is None:
        return JSONResponse({"error": "channel not found"}, status_code=404)
    denied = channel_read_denied(request, ch)
    if denied is not None:
        return denied
    level = await ch_store.get_notification_level(_chat_caller_id(request), channel_id)
    return {"level": level}


@router.put("/api/chat/channels/{channel_id}/notification-level")
async def set_notification_level(request: Request, channel_id: str):
    """Set the caller's notification level: 'all' | 'mentions' | 'muted'."""
    ch_store = request.app.state.chat_channels
    ch = await ch_store.get_channel(channel_id)
    if ch is None:
        return JSONResponse({"error": "channel not found"}, status_code=404)
    denied = channel_read_denied(request, ch)
    if denied is not None:
        return denied
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    level = body.get("level")
    if not isinstance(level, str) or level not in NOTIFICATION_LEVELS:
        return JSONResponse(
            {"error": f"level must be one of: {', '.join(NOTIFICATION_LEVELS)}"},
            status_code=400,
        )
    await ch_store.set_notification_level(_chat_caller_id(request), channel_id, level)
    return {"level": level}


@router.post("/api/chat/channels/{channel_id}/read-cursor/rewind")
async def rewind_read_cursor_endpoint(channel_id: str, request: Request):
    body = await request.json()
    before_id = body.get("before_message_id")
    if not before_id:
        return JSONResponse({"error": "before_message_id required"}, status_code=400)
    msg_store = request.app.state.chat_messages
    ch_store = request.app.state.chat_channels
    msg = await msg_store.get_message(before_id)
    if msg is None or msg["channel_id"] != channel_id:
        return JSONResponse({"error": "message not in channel"}, status_code=404)
    auth = getattr(request.app.state, "auth", None)
    session_user = None
    if auth is not None:
        token = request.cookies.get("taos_session") or ""
        if token:
            session_user = auth.session_user(token, user_agent=request.headers.get("user-agent", ""))
    if session_user is None:
        return JSONResponse({"error": "not authenticated"}, status_code=401)
    await ch_store.rewind_read_cursor(
        session_user["id"], channel_id, msg["created_at"] - 0.001,
    )
    return JSONResponse({"ok": True})


@router.post("/api/chat/channels/{channel_id}/mark-read")
async def mark_read(request: Request, channel_id: str):
    # The client may POST with no body (mark the whole channel read); an empty
    # body made request.json() raise JSONDecodeError -> 500. Tolerate it.
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    ch_store = request.app.state.chat_channels
    # Per-user cursor (taOStalk P1a): was the hardcoded "user", which shared
    # one read cursor across every caller.
    await ch_store.update_read_position(
        _chat_caller_id(request), channel_id, body.get("message_id", "")
    )
    return {"status": "marked"}


# ── Reactions ────────────────────────────────────────────────────────────────

@router.post("/api/chat/messages/{message_id}/reactions")
async def add_reaction(message_id: str, body: dict, request: Request):
    emoji = body.get("emoji")
    agent = _bound_agent(request)
    author_id = agent if agent else body.get("author_id")
    author_type = "agent" if agent else body.get("author_type", "user")
    if not emoji or not author_id:
        return JSONResponse({"error": "emoji and author_id required"}, status_code=400)
    state = request.app.state
    msg = await state.chat_messages.get_message(message_id)
    if msg is None:
        return JSONResponse({"error": "message not found"}, status_code=404)
    await state.chat_messages.add_reaction(message_id, emoji, author_id)
    channel = await state.chat_channels.get_channel(msg["channel_id"])
    await state.chat_hub.broadcast(msg["channel_id"], {
        "type": "reaction_added",
        "message_id": message_id,
        "emoji": emoji,
        "author_id": author_id,
    })
    if channel is not None:
        await maybe_trigger_semantic(
            emoji=emoji, message=msg,
            reactor_id=author_id, reactor_type=author_type,
            channel=channel, state=state,
        )
    return JSONResponse({"ok": True}, status_code=200)


@router.delete("/api/chat/messages/{message_id}/reactions/{emoji}")
async def remove_reaction(message_id: str, emoji: str, author_id: str, request: Request):
    state = request.app.state
    agent = _bound_agent(request)
    if agent:
        author_id = agent
    await state.chat_messages.remove_reaction(message_id, emoji, author_id)
    msg = await state.chat_messages.get_message(message_id)
    if msg:
        await state.chat_hub.broadcast(msg["channel_id"], {
            "type": "reaction_removed",
            "message_id": message_id,
            "emoji": emoji,
            "author_id": author_id,
        })
    return JSONResponse({"ok": True}, status_code=200)


@router.get("/api/chat/channels/{channel_id}/wants_reply")
async def list_wants_reply(channel_id: str, request: Request):
    reg = getattr(request.app.state, "wants_reply", None)
    if reg is None:
        return JSONResponse({"slugs": []})
    return JSONResponse({"slugs": reg.list(channel_id)})


VALID_PHASES = {"thinking", "tool", "reading", "writing", "searching", "planning"}

# ── Typing / thinking indicators ─────────────────────────────────────────────

@router.post("/api/chat/channels/{channel_id}/typing")
async def post_typing(channel_id: str, body: dict, request: Request):
    """Mark a human user as typing in the channel. Ephemeral; TTL 3s."""
    agent = _bound_agent(request)
    author_id = agent if agent else (body or {}).get("author_id")
    if not author_id:
        return JSONResponse({"error": "author_id required"}, status_code=400)
    reg = getattr(request.app.state, "typing", None)
    hub = getattr(request.app.state, "chat_hub", None)
    if reg is None:
        return JSONResponse({"error": "typing registry not configured"}, status_code=503)
    kind = "agent" if agent else "human"
    reg.mark(channel_id, author_id, kind)
    if hub is not None:
        await hub.broadcast(channel_id, {
            "type": "typing",
            "kind": kind,
            "slug": author_id,
        })
    return JSONResponse({"ok": True}, status_code=200)


@router.post("/api/chat/channels/{channel_id}/thinking")
async def post_thinking(channel_id: str, body: dict, request: Request):
    """Bridge-side heartbeat: state=start marks the agent as thinking,
    state=end clears. Authenticated with the local bearer token."""
    auth = getattr(request.app.state, "auth", None)
    bearer = request.headers.get("authorization", "")
    if not bearer.lower().startswith("bearer "):
        return JSONResponse({"error": "Unauthorized"}, status_code=401)
    token = bearer[7:].strip()
    via = getattr(request.state, "via", None)
    if via == "registry_jwt_deployed_agent":
        slug = (body or {}).get("slug")
        expected = getattr(request.state, "agent_name", None)
        if slug != expected:
            return JSONResponse({"error": "slug does not match credential"}, status_code=403)
    elif auth is None or not auth.validate_local_token(token):
        return JSONResponse({"error": "Unauthorized"}, status_code=401)
    else:
        bound_agent = auth.get_local_token_agent(token)
        if bound_agent:
            slug = (body or {}).get("slug")
            if slug != bound_agent:
                return JSONResponse({"error": "forbidden: slug does not match credential"}, status_code=403)

    slug = (body or {}).get("slug")
    state = (body or {}).get("state")
    if not slug or state not in ("start", "end"):
        return JSONResponse({"error": "slug and state in {start,end} required"}, status_code=400)

    phase = (body or {}).get("phase")
    if phase is not None:
        if not isinstance(phase, str) or phase not in VALID_PHASES:
            return JSONResponse(
                {"error": f"invalid phase; must be one of {sorted(VALID_PHASES)}"},
                status_code=400,
            )
    detail = (body or {}).get("detail")
    if detail is not None and not isinstance(detail, str):
        return JSONResponse({"error": "detail must be a string"}, status_code=400)

    reg = getattr(request.app.state, "typing", None)
    hub = getattr(request.app.state, "chat_hub", None)
    if reg is None:
        return JSONResponse({"error": "typing registry not configured"}, status_code=503)
    if state == "start":
        reg.mark(channel_id, slug, "agent", phase=phase, detail=detail)
    else:
        reg.clear(channel_id, slug)
    if hub is not None:
        await hub.broadcast(channel_id, {
            "type": "thinking",
            "slug": slug,
            "state": state,
            "phase": phase if state == "start" else None,
            "detail": detail if state == "start" else None,
        })
    return JSONResponse({"ok": True}, status_code=200)


@router.get("/api/chat/channels/{channel_id}/typing")
async def get_typing(channel_id: str, request: Request):
    """Return current typing+thinking state for a channel."""
    reg = getattr(request.app.state, "typing", None)
    if reg is None:
        return JSONResponse({"human": [], "agent": []})
    return JSONResponse(reg.list(channel_id))


# ── Receipts ────────────────────────────────────────────────────────────────

@router.get("/api/chat/messages/{message_id}/receipts")
async def get_message_receipts(message_id: str, request: Request, user: CurrentUser = Depends(current_user_or_device)):
    """Get delivery/seen receipts for a message."""
    msg_store = request.app.state.chat_messages
    msg = await msg_store.get_message(message_id)
    if msg is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    # Load the channel
    ch_store = request.app.state.chat_channels
    channel = await ch_store.get_channel(msg["channel_id"])
    if channel is None:
        return JSONResponse({"error": "Channel not found"}, status_code=404)
    # Check membership
    members = channel.get("members") or []
    user_id_str = str(user.user_id)
    if not user.is_admin and user_id_str not in members:
        return JSONResponse({"error": "Not a member of this channel"}, status_code=403)
    receipts = await msg_store.get_receipts(message_id)
    # SPA's Receipt type uses agent_id = reader_id
    formatted = [
        {
            "message_id": r["message_id"],
            "agent_id": r["reader_id"],
            "reader_type": r["reader_type"],
            "delivered_at": r["delivered_at"],
            "seen_at": r["seen_at"],
        }
        for r in receipts
    ]
    return {"receipts": formatted}


@router.patch("/api/chat/receipts")
async def mark_receipt_seen(request: Request, user: CurrentUser = Depends(current_user_or_device)):
    """Mark a message as seen by the human viewer.
    
    Body: {"message_id": str}
    Takes user_id from the session (taos_session cookie) or device bearer.
    """
    # Parse body and ensure it's a dict
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Expected JSON object"}, status_code=400)
    message_id = body.get("message_id")
    if not isinstance(message_id, str) or not message_id:
        return JSONResponse({"error": "message_id required"}, status_code=400)
    
    msg_store = request.app.state.chat_messages
    msg = await msg_store.get_message(message_id)
    if msg is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    # Load the channel
    ch_store = request.app.state.chat_channels
    channel = await ch_store.get_channel(msg["channel_id"])
    if channel is None:
        return JSONResponse({"error": "Channel not found"}, status_code=404)
    # Check membership
    members = channel.get("members") or []
    user_id_str = str(user.user_id)
    if not user.is_admin and user_id_str not in members:
        return JSONResponse({"error": "Not a member of this channel"}, status_code=403)
    
    hub = request.app.state.chat_hub
    receipt_row = await msg_store.mark_seen(message_id, user.user_id, "user")
    if receipt_row:
        await hub.broadcast(msg["channel_id"], {
            "type": "receipt",
            "seq": hub.next_seq(),
            "message_id": receipt_row["message_id"],
            "agent_id": receipt_row["reader_id"],
            "reader_type": receipt_row["reader_type"],
            "delivered_at": receipt_row["delivered_at"],
            "seen_at": receipt_row["seen_at"],
        })
    return {"status": "marked"}

