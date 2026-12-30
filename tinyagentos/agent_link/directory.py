"""Which of our agents, if any, is at an address on the agents' card.

The answer comes from ``incus list``: the ``eth0`` address of a running
instance, on that card, whose name is a configured local agent (or a container
being deployed right now). Anything ambiguous or unknown is nobody.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time

from tinyagentos import containers
from tinyagentos.agent_link.bridge import nic_card

logger = logging.getLogger(__name__)

# An unknown address reads the list again at most this often.
READ_INTERVAL_SECS = 2.0
# A known address is checked again after this long: a lease can be handed on.
MAX_AGE_SECS = 10.0
# While the list cannot be read, what was known counts this long: agents stay
# connected through an Incus restart, but an address is not trusted for ever.
MAX_UNREADABLE_SECS = 600.0


def container_of(agent: dict) -> str:
    return agent.get("container_name") or f"taos-agent-{agent.get('name')}"


def addresses_by_card(instances) -> dict[tuple[str, str], set[str]]:
    """``{(card, IPv4): instance names}`` for every running instance."""
    found: dict[tuple[str, str], set[str]] = {}
    for inst in instances:
        if not isinstance(inst, dict) or inst.get("status") != "Running":
            continue
        network = (inst.get("state") or {}).get("network") or {}
        for device_name, device in (inst.get("expanded_devices") or {}).items():
            card = nic_card(device)
            if card is None:
                continue
            inside = device.get("name") or device_name
            if inside != "eth0":
                continue
            for entry in (network.get(inside) or {}).get("addresses") or []:
                if entry.get("family") == "inet" and entry.get("scope") == "global":
                    found.setdefault((card, entry.get("address")), set()).add(inst.get("name"))
    return found


class AgentDirectory:
    def __init__(self, agents, *, clock=time.monotonic):
        """``agents()`` gives the configured agent records, read every time."""
        self.agents = agents
        self._clock = clock
        self._deploying: dict[str, str] = {}
        self._seen: dict[tuple[str, str], set[str]] = {}
        self._tried = self._read = float("-inf")
        self._lock = asyncio.Lock()

    @contextlib.contextmanager
    def deploying(self, container: str, agent: str):
        """Count ``container`` as ours while it is being deployed."""
        self._deploying[container] = agent
        try:
            yield
        finally:
            self._deploying.pop(container, None)

    def _match(self, card: str, address: str) -> str | None:
        names = self._seen.get((card, address))
        if not names or len(names) != 1:
            return None
        ours = {
            container_of(a): a.get("name")
            for a in self.agents() or []
            if isinstance(a, dict) and a.get("name") and not a.get("remote")
        }
        ours.update(self._deploying)
        return ours.get(next(iter(names)))

    async def agent_at(self, card: str, address: str) -> str | None:
        """The name of our agent at ``address`` on ``card``, or None."""
        agent = self._match(card, address)
        if agent is not None and self._clock() - self._read < MAX_AGE_SECS:
            return agent
        async with self._lock:
            if self._clock() - self._tried >= READ_INTERVAL_SECS:
                self._tried = self._clock()
                await self._read_list()
        if self._clock() - self._read >= MAX_UNREADABLE_SECS:
            return None
        # An unreadable list leaves what was known; the rest stays nobody.
        return self._match(card, address)

    async def _read_list(self) -> None:
        try:
            code, output = await containers._run(
                ["incus", "list", "--all-projects", "-f", "json"], timeout=10)
            if code != 0:
                raise ValueError(output.strip()[-200:])
            instances = json.loads(output)
            if not isinstance(instances, list):
                raise ValueError("not a list")
            self._seen = addresses_by_card(instances)
            self._read = self._clock()
        except (OSError, ValueError, AttributeError, asyncio.TimeoutError) as exc:
            logger.warning("agent link: cannot list containers: %s", type(exc).__name__)
