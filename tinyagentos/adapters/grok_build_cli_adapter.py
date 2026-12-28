"""Grok Build CLI adapter: one headless ``grok`` turn mapped onto taOS's reply kinds.

Drives the Grok Build harness of the system taOS Agent (see
:mod:`tinyagentos.grok_build_runtime`). Same interface as
:class:`~tinyagentos.adapters.kilo_cli_adapter.KiloCliAdapter`, so the taOS
Agent chat route drives either one unchanged. ``grok --output-format json``
returns one object per turn, so a good turn is the whole reply as one
``delta`` (the chat route streams deltas) followed by the ``final``.
``prompt()`` never raises for a failed turn.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from tinyagentos.grok_build_runtime import GrokBuildHarness

logger = logging.getLogger(__name__)


@dataclass
class GrokBuildCliConfig:
    harness: GrokBuildHarness
    system: str | None = None
    """The taOS Agent's system prompt, prefixed to the first user turn of a
    grok session (``<system prompt>\\n\\n<user text>``); resumed turns send
    the user text only."""


class GrokBuildCliAdapter:
    def __init__(self, config: GrokBuildCliConfig, sink) -> None:
        self._cfg = config
        self._sink = sink
        self.session_id: str | None = None

    async def _emit(self, reply: dict) -> None:
        try:
            res = self._sink(reply)
            if asyncio.iscoroutine(res):
                await res
        except Exception:
            logger.exception("grok_build_cli_adapter: sink raised for reply kind=%s", reply.get("kind"))

    async def ensure_session(self) -> str | None:
        """grok creates the session on the first turn; until then this is
        whatever the caller restored (or None)."""
        return self.session_id

    async def prompt(self, text: str, trace_id: str | None = None,
                     attachments: list[dict] | None = None) -> None:
        if attachments:
            await self._emit({
                "kind": "error", "trace_id": trace_id,
                "error": "attachments are not supported by the Grok Build taOS Agent yet; "
                         "send the message without them",
            })
            return
        message = text
        if self.session_id is None and self._cfg.system:
            message = f"{self._cfg.system}\n\n{text}"
        try:
            result = await self._cfg.harness.run_turn(message, self.session_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - degrade to an error reply
            logger.error("grok_build_cli_adapter: turn failed: %s", type(exc).__name__)
            self.session_id = None  # never resume a session that just failed
            await self._emit({"kind": "error", "trace_id": trace_id,
                              "error": f"the taOS agent (grok-build) failed: {exc}"})
            return
        if result.returncode != 0 or result.timed_out:
            # A failed resume would fail every later turn: start fresh next time.
            self.session_id = None
            why = result.detail or "no answer"
            await self._emit({"kind": "error", "trace_id": trace_id,
                              "error": f"the taOS agent (grok-build) returned no answer: {why}"})
            return
        if result.session_id:
            self.session_id = result.session_id
        if result.reply:
            await self._emit({"kind": "delta", "trace_id": trace_id, "content": result.reply})
        await self._emit({"kind": "final", "trace_id": trace_id, "content": result.reply})

    async def close(self) -> None:
        return None
