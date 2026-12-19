from __future__ import annotations

import logging
import time

import httpx

from tinyagentos.adapters.retry_policy import ROUTER_TIMEOUT_SECONDS
from pathlib import Path
from tinyagentos.channel_hub.message import IncomingMessage, OutgoingMessage, parse_inline_hints
from tinyagentos.archive_spool import record_lossless
from tinyagentos.session_turns import stamp_turn
from tinyagentos.turn_ingest import enqueue_turn

logger = logging.getLogger(__name__)


class MessageRouter:
    def __init__(self):
        self._agent_ports: dict[str, int] = {}  # agent_name -> adapter port
        self._channel_assignments: dict[str, str] = {}  # "platform:bot_id" -> agent_name
        self._next_port = 9001
        self._session_turns = None
        self._turn_ingest = None

    def assign_channel(self, platform: str, bot_id: str, agent_name: str):
        key = f"{platform}:{bot_id}"
        self._channel_assignments[key] = agent_name

    def get_agent_for_channel(self, platform: str, bot_id: str) -> str | None:
        return self._channel_assignments.get(f"{platform}:{bot_id}")

    def register_adapter(self, agent_name: str, port: int):
        self._agent_ports[agent_name] = port

    def get_adapter_port(self, agent_name: str) -> int | None:
        return self._agent_ports.get(agent_name)

    def allocate_port(self, agent_name: str) -> int:
        port = self._next_port
        self._next_port += 1
        self._agent_ports[agent_name] = port
        return port

    def set_session_turns(self, session_turns) -> None:
        """Set the per-session turn counter that stamps archived messages."""
        self._session_turns = session_turns

    def set_turn_ingest(self, queue) -> None:
        """Set the queue that delivers turns to taOSmd's ingest."""
        self._turn_ingest = queue

    def set_archive(self, archive) -> None:
        """Set the archive store for zero-loss message capture."""
        self._archive = archive

    def set_data_dir(self, data_dir: Path) -> None:
        """Set the data directory for spool file path."""
        self._data_dir = data_dir

    async def route_message(self, agent_name: str, message: IncomingMessage) -> OutgoingMessage | None:
        port = self._agent_ports.get(agent_name)
        if not port:
            logger.warning(f"No adapter registered for agent '{agent_name}'")
            return None

        # Archive inbound message (zero-loss layer — never loses a message)
        await self._archive_message(agent_name, message, direction="inbound")

        try:
            # Same constant the adapters size their retry budget against, so
            # neither side can drift into retrying past this deadline.
            async with httpx.AsyncClient(timeout=ROUTER_TIMEOUT_SECONDS) as client:
                resp = await client.post(
                    f"http://localhost:{port}/message",
                    json={
                        "id": message.id,
                        "from_id": message.from_id,
                        "from_name": message.from_name,
                        "platform": message.platform,
                        "channel_id": message.channel_id,
                        "text": message.text,
                        "attachments": message.attachments,
                        "reply_to": message.reply_to,
                    },
                )
                resp.raise_for_status()
                data = resp.json()

                # Check if response is structured or plain text with hints
                if isinstance(data.get("content"), str) and not data.get("buttons"):
                    parsed = parse_inline_hints(data["content"])
                    if parsed.buttons or parsed.images:
                        await self._archive_message(agent_name, parsed, direction="outbound",
                                                     platform=message.platform, channel_id=message.channel_id)
                        return parsed

                response = OutgoingMessage(
                    content=data.get("content", ""),
                    buttons=data.get("buttons", []),
                    images=data.get("images", []),
                    cards=data.get("cards", []),
                    reply_to=data.get("reply_to"),
                    passthrough=data.get("passthrough", False),
                    passthrough_platform=data.get("platform", ""),
                    passthrough_payload=data.get("payload", {}),
                )

                # Archive outbound response
                await self._archive_message(agent_name, response, direction="outbound",
                                             platform=message.platform, channel_id=message.channel_id)
                return response
        except Exception as e:
            logger.error(f"Failed to route message to {agent_name}: {e}")
            return None

    async def _archive_message(self, agent_name: str, message, direction: str,
                                platform: str = "", channel_id: str = "") -> None:
        """Archive a channel message to the zero-loss layer. Never blocks routing."""
        archive = getattr(self, "_archive", None)
        if not archive and self._turn_ingest is None:
            return
        # One session per platform conversation.  The turn is allocated here,
        # before the write and outside the try below, so a counter failure is
        # logged and written as unknown rather than swallowed.
        if isinstance(message, IncomingMessage):
            fields = await stamp_turn(
                self._session_turns,
                f"{message.platform}:{message.channel_id}" if message.channel_id else None,
                owner=message.from_id,
                timestamp=message.timestamp,
            )
        elif isinstance(message, OutgoingMessage):
            fields = await stamp_turn(
                self._session_turns,
                f"{platform}:{channel_id}" if channel_id else None,
                owner=agent_name,
                timestamp=time.time(),
            )
        else:
            return
        # The turn also goes to the agent's own taOSmd shelf through ingest,
        # queued off the routing path (see tinyagentos/turn_ingest.py).
        if isinstance(message, IncomingMessage):
            await enqueue_turn(
                self._turn_ingest,
                turn_id=f"hub:{message.platform}:{message.id}" if message.id else None,
                shelves=[agent_name], role="user", text=message.text, fields=fields,
            )
        else:
            await enqueue_turn(
                self._turn_ingest,
                turn_id=(f"hub:{fields['session_id']}#{fields['turn_index']}"
                         if isinstance(fields["turn_index"], int) else None),
                shelves=[agent_name], role="assistant", text=message.content, fields=fields,
            )
        if not archive:
            return
        data_dir = getattr(self, "_data_dir", None)
        if data_dir is None:
            logger.debug("archive spool: data_dir not set on MessageRouter, skipping spool")
            try:
                if isinstance(message, IncomingMessage):
                    await archive.record(
                        "conversation",
                        {
                            "content": message.text,
                            "from_id": message.from_id,
                            "from_name": message.from_name,
                            "platform": message.platform,
                            "channel_id": message.channel_id,
                            "direction": "inbound",
                            "message_id": message.id,
                            **fields,
                        },
                        agent_name=agent_name,
                        summary=f"[{message.platform}] {message.from_name}: {message.text[:80]}",
                    )
                else:
                    await archive.record(
                        "conversation",
                        {
                            "content": message.content,
                            "platform": platform,
                            "channel_id": channel_id,
                            "direction": "outbound",
                            **fields,
                        },
                        agent_name=agent_name,
                        summary=f"[{platform}→] {message.content[:80]}",
                    )
            except Exception:
                pass  # Never block message routing for archive failures
            return

        spool_path = data_dir / "archive" / "spool.jsonl"
        if isinstance(message, IncomingMessage):
            await record_lossless(
                archive,
                "conversation",
                {
                    "content": message.text,
                    "from_id": message.from_id,
                    "from_name": message.from_name,
                    "platform": message.platform,
                    "channel_id": message.channel_id,
                    "direction": "inbound",
                    "message_id": message.id,
                    **fields,
                },
                agent_name=agent_name,
                summary=f"[{message.platform}] {message.from_name}: {message.text[:80]}",
                spool_path=spool_path,
            )
        elif isinstance(message, OutgoingMessage):
            await record_lossless(
                archive,
                "conversation",
                {
                    "content": message.content,
                    "platform": platform,
                    "channel_id": channel_id,
                    "direction": "outbound",
                    **fields,
                },
                agent_name=agent_name,
                summary=f"[{platform}→] {message.content[:80]}",
                spool_path=spool_path,
            )
