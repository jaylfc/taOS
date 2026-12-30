"""Which card agents are on, and what the kernel says about it.

The bridge is the ``network`` (managed) or ``parent`` (unmanaged) of the
``eth0`` nic in the ``default`` profile of the project taOS deploys into,
which is the client's ambient project: the one ``incus launch`` uses. It is
never guessed from a name. The address and interface number come from the
kernel, so watching them costs no Incus call.

``python -m tinyagentos.agent_link.bridge`` prints ``card llm_port
controller_port`` per bridge; the installer's firewall step reads it.
"""
from __future__ import annotations

import asyncio
import logging
import socket
import struct

import yaml

from tinyagentos import containers

logger = logging.getLogger(__name__)

_SIOCGIFADDR = 0x8915
_IFNAMSIZ = 16


def nic_card(device: dict) -> str | None:
    """The host card a nic device hangs on, or None."""
    if not isinstance(device, dict) or device.get("type") != "nic":
        return None
    card = device.get("network") or device.get("parent")
    return card if isinstance(card, str) and card else None


async def default_bridges() -> list[str]:
    """The bridge(s) of new agents, or [] when Incus cannot say."""
    try:
        code, output = await containers._run(["incus", "profile", "show", "default"], timeout=30)
    except (OSError, asyncio.TimeoutError) as exc:
        logger.info("agent link: cannot read the default profile: %s", type(exc).__name__)
        return []
    if code != 0:
        logger.info("agent link: cannot read the default profile: %s", output.strip()[-200:])
        return []
    try:
        devices = (yaml.safe_load(output) or {}).get("devices") or {}
        cards = [
            nic_card(device) for name, device in devices.items()
            if isinstance(device, dict) and "eth0" in (name, device.get("name"))
        ]
    except (yaml.YAMLError, AttributeError):
        logger.warning("agent link: the default profile is not readable YAML")
        return []
    return [card for card in cards if card]


def card_address(card: str) -> tuple[str, int] | None:
    """``(IPv4 address, interface number)`` of ``card``, or None."""
    name = card.encode()
    if not name or len(name) >= _IFNAMSIZ:
        return None
    try:
        import fcntl

        index = socket.if_nametoindex(card)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            reply = fcntl.ioctl(probe.fileno(), _SIOCGIFADDR, struct.pack("256s", name))
    except (OSError, ImportError):
        return None
    return socket.inet_ntoa(reply[20:24]), index


def _main() -> int:
    from tinyagentos import llm_gateway
    from tinyagentos.agent_controller_listener import agent_controller_port
    from tinyagentos.app import PROJECT_DIR
    from tinyagentos.config import load_config

    config = load_config(PROJECT_DIR / "data" / "config.yaml")
    cards = asyncio.run(default_bridges())
    for card in cards:
        print(card, llm_gateway.agent_port(config), agent_controller_port(config))
    return 0 if cards else 1


if __name__ == "__main__":
    raise SystemExit(_main())
