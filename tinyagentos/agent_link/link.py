"""The agent link of a running controller: started and stopped by the lifespan."""
from __future__ import annotations

import asyncio
import functools
import logging
import sys

from tinyagentos.agent_controller_listener import create_agent_controller_app
from tinyagentos.agent_link import credentials, forwarder
from tinyagentos.agent_link.bridge import default_bridges
from tinyagentos.agent_link.directory import AgentDirectory, container_of
from tinyagentos.agent_link.sender import create_sender_app
from tinyagentos.agent_link.updates import NotReady, is_linked, update_container
from tinyagentos.agent_link.watcher import LinkListeners
from tinyagentos.llm_gateway.listener import create_agent_listener_app

logger = logging.getLogger(__name__)

# Waits between bridge lookups until Incus answers; the last one repeats.
LOOKUP_DELAYS = (5.0, 10.0, 20.0, 40.0, 60.0)
# After the first pass: containers that were still starting with the machine.
SECOND_PASS_SECS = 60.0
# A container that has just started may not have its systemd up yet.
UPDATE_ATTEMPTS = 8
RETRY_DELAY_SECS = 3.0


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
                credentials.controller_refusal, auth=getattr(state, "auth", None), data_dir=data_dir,
                agents=directory.agents)),
    }


class LinkError(RuntimeError):
    """Why an agent cannot be linked over the bridge, in plain words."""


class AgentLink:
    def __init__(self, app, *, llm_port: int, ctl_port: int):
        self.app = app
        self.llm_port, self.ctl_port = llm_port, ctl_port
        self.directory = AgentDirectory(self.agents)
        self.listeners = LinkListeners(lambda card: link_apps(
            app, card, self.directory, llm_port=llm_port, ctl_port=ctl_port))
        self._task: asyncio.Task | None = None
        self._updates: set[asyncio.Task] = set()
        self._update_lock = asyncio.Lock()
        self._passed_once = False
        self._second: asyncio.Task | None = None

    def agents(self) -> list:
        return getattr(getattr(self.app.state, "config", None), "agents", None) or []

    async def refresh(self) -> set[str]:
        """Look the bridge up again and bring the sockets up to date."""
        cards = await default_bridges()
        if cards:
            self.listeners.set_cards(cards)
        changed = await self.listeners.tick()
        if changed:  # the watcher will not see this change a second time
            self._spawn(self._on_bound(changed))
        return changed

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

    def _spawn(self, work) -> None:
        task = asyncio.create_task(work)
        self._updates.add(task)
        task.add_done_callback(self._updates.discard)

    async def settled(self) -> None:
        """Wait for the updates that are under way (the second pass excluded)."""
        while self._updates:
            await asyncio.wait(set(self._updates))

    async def _update_one(self, container: str) -> None:
        for attempt in range(UPDATE_ATTEMPTS):
            if attempt:
                await asyncio.sleep(RETRY_DELAY_SECS)
            async with self._update_lock:
                try:
                    problem = await update_container(self, container)
                    break  # it was worked on; a failed check is not repeated
                except (NotReady, forwarder.ForwarderError, OSError, asyncio.TimeoutError) as exc:
                    problem = str(exc) or type(exc).__name__
                except LinkError as exc:
                    problem = str(exc)
                    break
                except Exception as exc:  # noqa: BLE001 - one agent must not stop the others
                    logger.exception("agent link: updating %s failed", container)
                    problem = type(exc).__name__
                    break
        if not problem:
            return
        logger.warning("agent link: %s is not reaching taOS: %s", container, problem)

    async def update_agents(self) -> None:
        """Every running linked agent gets the current target."""
        for agent in [a for a in self.agents() if is_linked(a)]:
            await self._update_one(container_of(agent))

    def started(self, container: str) -> None:
        """A container was started: a linked agent gets the current target."""
        if any(is_linked(a) and container_of(a) == container for a in self.agents()):
            self._spawn(self._update_one(container))

    async def _second_pass(self) -> None:
        await asyncio.sleep(SECOND_PASS_SECS)
        await self.update_agents()

    async def _on_bound(self, cards: set[str]) -> None:
        first, self._passed_once = not self._passed_once, True
        await self.update_agents()
        if first:
            self._second = asyncio.create_task(self._second_pass())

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
        tasks = [t for t in (self._task, self._second, *self._updates) if t is not None]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=5)
        await self.listeners.close()


_current: AgentLink | None = None


def current() -> AgentLink | None:
    return _current


def after_start(container: str) -> None:
    """``containers`` calls this once a container has been started."""
    if _current is not None:
        _current.started(container)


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
