"""The agent link of a running controller: started and stopped by the lifespan."""
from __future__ import annotations

import asyncio
import functools
import logging
import sys

from tinyagentos.agent_controller_listener import create_agent_controller_app
from tinyagentos.agent_link import credentials, forwarder
from tinyagentos.agent_link.bridge import default_bridges
from tinyagentos.agent_link.directory import AgentDirectory
from tinyagentos.agent_link.sender import create_sender_app
from tinyagentos.agent_link.watcher import LinkListeners
from tinyagentos.llm_gateway.listener import create_agent_listener_app

logger = logging.getLogger(__name__)

# Waits between bridge lookups until Incus answers; the last one repeats.
LOOKUP_DELAYS = (5.0, 10.0, 20.0, 40.0, 60.0)


def link_apps(main_app, card: str, directory, *, llm_port: int, ctl_port: int) -> dict:
    """``{port: app}`` for one card: the two loopback listeners' own apps,
    each behind the sender check. A port of 0 is left out by the caller."""
    state = getattr(main_app, "state", None)
    data_dir = getattr(state, "data_dir", None)
    llm = create_agent_listener_app(
        main_app, identity=getattr(state, "llm_gateway_listener_identity", None))
    ctl = create_agent_controller_app(
        main_app, identity=getattr(state, "agent_controller_listener_identity", None))
    return {
        llm_port: create_sender_app(
            llm, card=card, directory=directory, drop_cookies=True,
            refuse=functools.partial(credentials.llm_refusal, data_dir=data_dir)),
        ctl_port: create_sender_app(
            ctl, card=card, directory=directory,
            refuse=functools.partial(
                credentials.controller_refusal, auth=getattr(state, "auth", None), data_dir=data_dir)),
    }


class LinkError(RuntimeError):
    """Why an agent cannot be linked over the bridge, in plain words."""


class AgentLink:
    def __init__(self, app, *, llm_port: int, ctl_port: int):
        self.app = app
        self.llm_port, self.ctl_port = llm_port, ctl_port
        self.directory = AgentDirectory(
            lambda: getattr(getattr(app.state, "config", None), "agents", None) or [])
        self.listeners = LinkListeners(lambda card: link_apps(
            app, card, self.directory, llm_port=llm_port, ctl_port=ctl_port))
        self._task: asyncio.Task | None = None

    async def refresh(self) -> set[str]:
        """Look the bridge up again and bring the sockets up to date."""
        cards = await default_bridges()
        if cards:
            self.listeners.set_cards(cards)
        return await self.listeners.tick()

    def env_for(self, address: str, taos_port: int) -> dict:
        """``/etc/taos/link.env`` of a container reaching ``address``."""
        return {
            "TAOS_LINK_LLM": f"{address}:{self.llm_port}",
            "TAOS_LINK_CTL": f"{address}:{self.ctl_port}",
            "TAOS_LINK_LLM_LISTEN": "4000",
            "TAOS_LINK_CTL_LISTEN": str(taos_port),
        }

    async def check(self, container: str, env: dict) -> str | None:
        """None when the container reaches this start's own listeners."""
        state = self.app.state
        return await forwarder.check_from_inside(container, [
            (env["TAOS_LINK_LLM_LISTEN"], "x-taos-llm-listener",
             getattr(state, "llm_gateway_listener_identity", None)),
            (env["TAOS_LINK_CTL_LISTEN"], "x-taos-agent-listener",
             getattr(state, "agent_controller_listener_identity", None)),
        ])

    def _address(self) -> tuple[str, str]:
        """``(card, address)`` new agents reach, or ``LinkError``."""
        if not self.listeners.cards:
            raise LinkError("taOS found no agents' bridge in Incus's default profile")
        card = self.listeners.cards[0]
        address = self.listeners.address(card)
        if address is None:
            why = self.listeners.failures.get(card, card)
            raise LinkError(f"taOS cannot listen on the agents' network card ({why})")
        return card, address

    async def attach(self, container: str, *, taos_port: int) -> None:
        """Write the forwarders into a new container and prove they work."""
        await self.refresh()
        card, address = self._address()
        env = self.env_for(address, taos_port)
        try:
            await forwarder.install(container, env)
        except forwarder.ForwarderError as exc:
            raise LinkError(f"the agent's container could not run systemd's forwarder ({exc})") from exc
        seen = await self.check(container, env)
        if seen:
            raise LinkError(
                f"the agent could not reach taOS over the bridge ({seen}; a firewall may be "
                f"blocking ports {self.llm_port} and {self.ctl_port} on {card})")

    async def _on_bound(self, cards: set[str]) -> None:
        return None

    async def _run(self) -> None:
        delays = list(LOOKUP_DELAYS)
        while not self.listeners.cards:
            cards = await default_bridges()
            if cards:
                self.listeners.set_cards(cards)
                break
            await asyncio.sleep(delays.pop(0) if len(delays) > 1 else delays[0])
        await self.listeners.run(self._on_bound)

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="agent-link")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.wait([self._task], timeout=5)
        await self.listeners.close()


_current: AgentLink | None = None


def current() -> AgentLink | None:
    return _current


def start_agent_link(app) -> None:
    """Lifespan hook. Runs only when ``__main__`` recorded the listener ports
    (so tests and embedded apps never touch Incus)."""
    global _current
    llm_port = getattr(app.state, "llm_gateway_agent_port", None)
    ctl_port = getattr(app.state, "agent_controller_port", None)
    if llm_port is None or ctl_port is None or sys.platform != "linux":
        return
    if not llm_port or not ctl_port:
        logger.warning("agent link: off, because an agent listener port is 0")
        return
    _current = AgentLink(app, llm_port=int(llm_port), ctl_port=int(ctl_port))
    _current.start()


async def stop_agent_link() -> None:
    global _current
    link, _current = _current, None
    if link is not None:
        await link.stop()
