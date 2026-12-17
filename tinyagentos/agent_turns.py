"""Which conversation is an agent answering right now.

The controller dispatches a chat message to an agent and later receives the
agent's final reply. Between the two the agent may call a taOS tool over MCP;
the tool needs to know where its output belongs without the model having to
name a channel. This tracker records "agent X is answering channel C, message
M" from dispatch to final reply.

When one agent has several unfinished messages, the oldest is the one being
answered (the bridges work through them in order). An entry that never gets a
final reply expires, so a lost reply can never pin an agent to an old channel.
"""
from __future__ import annotations

import time
from collections import OrderedDict

DEFAULT_TTL_S = 30 * 60


class AgentTurnTracker:
    def __init__(self, ttl_s: float = DEFAULT_TTL_S, clock=time.monotonic) -> None:
        self._ttl = ttl_s
        self._clock = clock
        # agent -> {message_id: (channel_id, started)} in dispatch order
        self._turns: dict[str, OrderedDict[str, tuple[str, float]]] = {}

    def begin(self, agent: str, message_id: str | None, channel_id: str | None) -> None:
        if not agent or not message_id or not channel_id:
            return
        self._turns.setdefault(agent, OrderedDict())[str(message_id)] = (channel_id, self._clock())

    def end(self, agent: str, message_id: str | None) -> None:
        turns = self._turns.get(agent)
        if turns is None or message_id is None:
            return
        turns.pop(str(message_id), None)
        if not turns:
            self._turns.pop(agent, None)

    def current(self, agent: str) -> dict | None:
        """The turn being answered: {"channel_id", "message_id"}, or None when unknown."""
        turns = self._turns.get(agent)
        if not turns:
            return None
        now = self._clock()
        for mid in [m for m, (_, started) in turns.items() if now - started > self._ttl]:
            del turns[mid]
        if not turns:
            self._turns.pop(agent, None)
            return None
        mid, (channel_id, _) = next(iter(turns.items()))
        return {"channel_id": channel_id, "message_id": mid}
