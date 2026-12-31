"""taOS-Grok Build bridge main loop.

taOS pushes user_message events over the agent's SSE channel; each event
becomes one headless ``grok`` run in the agent's workspace (one grok session
per taOS conversation, resumed with ``--resume``). The xAI key, when the
owner configured one, is read per turn from the 0600 grok.env file and given
only to the grok child; otherwise grok uses the person's own ``grok login``
session. A missing binary, a failed or timed-out turn each degrade to one
clear error reply. Dispatch, dedup, the per-conversation lock and the
bus-approval gate are the kilo bridge's (vendored modules).

Entry point (systemd): ``python3 -m grok_build_bridge.main``.
"""
from __future__ import annotations

import asyncio
import logging
import signal
import sys

from . import grok_cli
from .config import BridgeConfig
from .convlock import ConversationLocks
from .dedup import SeenGuard
from .events import map_grok_reply
from .identity_gate import offline_status_line, wait_for_bus_approval
from .taos_client import TaosClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [grok-build-bridge] %(message)s",
    stream=sys.stdout,
)
for _name in ("httpx", "httpcore"):  # they write the full address of every request
    logging.getLogger(_name).setLevel(logging.WARNING)
logger = logging.getLogger("grok-build-bridge")

#: Conversations whose grok session id is remembered (oldest dropped first).
MAX_SESSIONS = 500


def remember_session(sessions: dict[str, str], conversation_id: str, session_id: str) -> None:
    sessions.pop(conversation_id, None)
    sessions[conversation_id] = session_id
    while len(sessions) > MAX_SESSIONS:
        sessions.pop(next(iter(sessions)))


class GrokBridge:
    """One bridge instance per agent container."""

    def __init__(self, cfg: BridgeConfig) -> None:
        self._cfg = cfg
        self._taos = TaosClient(cfg.bridge_url, cfg.agent_name, cfg.local_token,
                                max_retries=cfg.max_retries)
        self._sessions: dict[str, str] = {}  # taOS conversation -> grok session
        self._seen = SeenGuard()
        self._tasks: set[asyncio.Task] = set()
        self._conversations = ConversationLocks()

    async def _post(self, channel: dict, evt: dict, kind: str, **fields) -> None:
        delivered = await self._taos.post_reply(
            channel,
            msg_id=evt.get("id", ""),
            trace_id=evt.get("trace_id") or evt.get("id", ""),
            kind=kind,
            channel_id=evt.get("channel_id"),
            **fields,
        )
        if delivered is False:  # post_reply already retried with backoff
            logger.error("reply not delivered id=%s kind=%s: the turn ran but taOS "
                         "never recorded the reply", evt.get("id", ""), kind)

    async def _turn(self, conversation_id: str, text: str) -> grok_cli.GrokReply:
        cfg = self._cfg
        reply = await grok_cli.run_turn(
            cfg.grok_binary, text, workspace=cfg.workspace, home=cfg.home,
            key=grok_cli.read_key_file(cfg.key_file),
            session_id=self._sessions.get(conversation_id),
            model=cfg.model or None, timeout=cfg.turn_timeout,
        )
        if reply.ok and reply.session_id:
            remember_session(self._sessions, conversation_id, reply.session_id)
        elif not reply.ok:
            # A failed resume would fail every later turn the same way; the
            # next message starts a fresh grok session instead.
            self._sessions.pop(conversation_id, None)
        return reply

    async def handle_user_message(self, channel: dict, evt: dict) -> None:
        """Run one taOS user message as one grok turn."""
        msg_id = evt.get("id", "")
        if msg_id and msg_id in self._seen:
            logger.debug("user_message id=%s already processed, skipping", msg_id)
            return
        if msg_id:  # mark at entry: a mid-turn redelivery is dropped, not re-run
            self._seen.mark(msg_id)
        conversation_id = evt.get("thread_id") or evt.get("channel_id") or "dm"
        text = evt.get("text", "")
        logger.info("turn start id=%s chars=%d", msg_id, len(text))
        async with self._conversations.held(conversation_id):
            await self._taos.post_thinking(channel, "start", evt.get("channel_id"))
            try:
                reply = await self._turn(conversation_id, text)
                for kind, payload in map_grok_reply(reply):
                    await self._post(channel, evt, kind, **payload)
            except grok_cli.GrokBinaryNotFoundError as exc:
                logger.error("grok binary missing: %s", exc)
                await self._post(channel, evt, "error",
                                 error=f"grok is not installed in this agent ({exc})")
            except Exception as exc:  # noqa: BLE001 - any failure is one error reply
                logger.exception("turn failed id=%s", msg_id)
                await self._post(channel, evt, "error", error=f"grok error: {exc}")
            finally:
                await self._taos.post_thinking(channel, "end", evt.get("channel_id"))

    def _dispatch_turn(self, channel: dict, evt: dict) -> None:
        """Spawn one turn under run_turn's semaphore, held by strong reference."""
        async def _guarded() -> None:
            await self._taos.run_turn(lambda e: self.handle_user_message(channel, e), evt)

        task = asyncio.create_task(_guarded())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _consume(self, channel: dict, stop: asyncio.Event) -> None:
        """Dispatch SSE events until the stream ends or *stop* is set; an idle
        subscription is cancelled at once rather than on the next message."""
        sub = self._taos.subscribe_events(channel)
        stopper = asyncio.ensure_future(stop.wait())
        try:
            while not stop.is_set():
                nxt = asyncio.ensure_future(sub.__anext__())
                await asyncio.wait({nxt, stopper}, return_when=asyncio.FIRST_COMPLETED)
                if not nxt.done():
                    nxt.cancel()
                    await asyncio.gather(nxt, return_exceptions=True)
                    return
                try:
                    evt = nxt.result()
                except StopAsyncIteration:
                    return
                self._dispatch_turn(channel, evt)
        finally:
            stopper.cancel()
            await sub.aclose()

    async def run_forever(self, stop: asyncio.Event) -> None:
        """Bootstrap, then subscribe to taOS SSE with exponential backoff."""
        boot = await self._taos.fetch_bootstrap()
        channel = boot["channel"]
        logger.info("bootstrap OK: agent=%s", boot.get("agent_name"))
        delay = self._cfg.reconnect_delay
        while not stop.is_set():
            try:
                await self._consume(channel, stop)
                delay = self._cfg.reconnect_delay
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - SSE drop, reconnect
                logger.warning("taOS SSE error: %s; reconnect in %.1fs", exc, delay)
                if stop.is_set():
                    break
                try:
                    await asyncio.wait_for(stop.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
                delay = min(delay * 2, 60.0)

    async def close(self) -> None:
        await self._taos.close()


async def _amain(gate_http=None, gate_sleep=None, gate_state_dir=None) -> None:
    cfg = BridgeConfig.from_env()
    approved = await wait_for_bus_approval(
        bridge_url=cfg.bridge_url, state_dir=gate_state_dir,
        http=gate_http, sleep=gate_sleep,
    )
    if not approved:
        logger.info(offline_status_line(gate_state_dir))
        return
    bridge = GrokBridge(cfg)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    try:
        await bridge.run_forever(stop)
    finally:
        await bridge.close()


def main() -> None:
    asyncio.run(_amain())


if __name__ == "__main__":
    main()
