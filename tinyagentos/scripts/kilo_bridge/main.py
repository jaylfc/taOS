"""taOS-Kilo bridge main loop.

Wires the two halves: taOS pushes user_message events over the agent's SSE
channel (live, no polling); each event becomes one kilo turn (one kilo
session per taOS conversation, reused across turns); kilo serve streams
delta/reasoning/tool_call/tool_result/final events back, which are mapped
by :mod:`kilo_bridge.events` and POSTed to the taOS reply endpoint.

Failure behaviour: a kilo serve that is down (or any transport failure)
degrades to a clear error reply, never a hang. Each turn is bounded by
``turn_timeout`` (default 1800 s). The taOS SSE subscription reconnects
with exponential backoff. The bus-approval gate runs before connecting.

Entry point (systemd): ``python3 -m kilo_bridge.main`` from
/opt/taos/kilo_bridge.
"""
from __future__ import annotations

import asyncio
import logging
import signal
import sys

from .config import BridgeConfig
from .dedup import SeenGuard
from .events import map_server_event
from .identity_gate import wait_for_bus_approval
from .kilo_client import KiloClient
from .taos_client import TaosClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [kilo-bridge] %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("kilo-bridge")


class KiloBridge:
    """One bridge instance per agent container."""

    def __init__(self, cfg: BridgeConfig) -> None:
        self._cfg = cfg
        self._taos = TaosClient(cfg.bridge_url, cfg.agent_name, cfg.local_token,
                                max_retries=cfg.max_retries)
        self._kilo = KiloClient(cfg.kilo_url, turn_timeout=cfg.turn_timeout)
        self._sessions: dict[str, str] = {}  # taOS conversation -> kilo session
        self._seen = SeenGuard()

    # ---------------------------------------------------------------- session

    async def _session_for(self, conversation_id: str) -> str:
        """Kilo session for a taOS conversation, created on first use."""
        existing = self._sessions.get(conversation_id)
        if existing:
            return existing
        session_id = await self._kilo.ensure_session(
            title=f"taOS-{self._cfg.agent_name}"
        )
        self._sessions[conversation_id] = session_id
        return session_id

    # ---------------------------------------------------------------- replies

    def _mark_seen(self, msg_id: str) -> None:
        self._seen.mark(msg_id)

    async def _post(self, channel: dict, evt: dict, kind: str, **fields) -> None:
        await self._taos.post_reply(
            channel,
            msg_id=evt.get("id", ""),
            trace_id=evt.get("trace_id") or evt.get("id", ""),
            kind=kind,
            channel_id=evt.get("channel_id"),
            **fields,
        )

    # ---------------------------------------------------------------- one turn

    async def handle_user_message(self, channel: dict, evt: dict) -> None:
        """Run one taOS user message as one kilo turn."""
        msg_id = evt.get("id", "")
        if msg_id and msg_id in self._seen:
            logger.info("user_message id=%s already processed, skipping", msg_id)
            return
        conversation_id = evt.get("thread_id") or evt.get("channel_id") or "dm"
        text = evt.get("text", "")
        logger.info("turn start id=%s chars=%d", msg_id, len(text))
        await self._taos.post_thinking(channel, "start", evt.get("channel_id"))
        try:
            session_id = await self._session_for(conversation_id)
            state = {"session_id": session_id, "text": "", "done": False}

            async def _run_turn() -> None:
                # Open the event stream BEFORE firing the prompt so events
                # that fire immediately after the 204 are not missed.
                async with await self._kilo.open_event_stream() as stream:
                    accepted = await self._kilo.prompt_async(session_id, text)
                    if not accepted:
                        await self._post(channel, evt, "error",
                                         error="kilo serve rejected the prompt")
                        return
                    async for raw_evt in self._kilo.iter_events(stream):
                        for kind, payload in map_server_event(raw_evt, state):
                            if kind in ("error",):
                                await self._post(channel, evt, "error", **payload)
                            elif kind == "final":
                                await self._post(channel, evt, "final",
                                                 content=payload.get("content", ""))
                            elif kind == "delta":
                                await self._post(channel, evt, "delta",
                                                 content=payload.get("content", ""))
                            elif kind == "reasoning":
                                await self._post(channel, evt, "reasoning",
                                                 content=payload.get("content", ""))
                            elif kind == "tool_call":
                                await self._post(channel, evt, "tool_call", **payload)
                            elif kind == "tool_result":
                                await self._post(channel, evt, "tool_result", **payload)
                        if state.get("done"):
                            return
                    if not state.get("done"):
                        await self._post(channel, evt, "error",
                                         error="kilo stream ended before session.idle")

            try:
                await asyncio.wait_for(_run_turn(), timeout=self._cfg.turn_timeout)
            except asyncio.TimeoutError:
                await self._post(channel, evt, "error",
                                 error=f"kilo turn exceeded {self._cfg.turn_timeout:.0f}s")
                return
        except Exception as exc:  # noqa: BLE001 - kilo down or any transport failure
            logger.exception("turn failed id=%s", msg_id)
            await self._post(channel, evt, "error", error=f"kilo error: {exc}")
        finally:
            await self._taos.post_thinking(channel, "end", evt.get("channel_id"))
            if msg_id:
                self._mark_seen(msg_id)

    # ---------------------------------------------------------------- SSE loop

    async def run_forever(self, stop: asyncio.Event) -> None:
        """Bootstrap, then subscribe to taOS SSE with exponential backoff."""
        boot = await self._taos.fetch_bootstrap()
        channel = boot["channel"]
        logger.info("bootstrap OK: agent=%s", boot.get("agent_name"))
        delay = self._cfg.reconnect_delay
        while not stop.is_set():
            try:
                async for evt in self._taos.subscribe_events(channel):
                    if stop.is_set():
                        break
                    asyncio.create_task(self.handle_user_message(channel, evt))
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
        await self._kilo.close()


async def _amain(gate_http=None, gate_sleep=None, gate_state_dir=None) -> None:
    cfg = BridgeConfig.from_env()
    # Bus-approval gate first: no taOS connection until the owner approved
    # the agent's bus scopes. Pending, denied or credential-less returns
    # False and the bridge stays offline (the gate's status file says why).
    approved = await wait_for_bus_approval(
        bridge_url=cfg.bridge_url, state_dir=gate_state_dir,
        http=gate_http, sleep=gate_sleep,
    )
    if not approved:
        logger.info("bus gate not approved; staying offline (see gate status file)")
        return
    bridge = KiloBridge(cfg)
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
