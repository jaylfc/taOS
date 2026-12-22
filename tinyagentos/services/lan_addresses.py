"""Which of this host's IPv4 addresses the mDNS publisher announces.

A controller also has addresses on container bridges and VPN tunnels. A
device on the home network cannot reach those, so only addresses that sit on
a real network card are announced. The test reads the kernel's /sys tree,
not interface names: a card has ``device``, and a bridge, bond or VLAN
reaches its card through ``lower_*`` links.
"""
from __future__ import annotations

import ipaddress
import logging
import socket
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

def _on_card(net: Path, name: str, seen: set[str]) -> bool:
    if name in seen:
        return False
    seen.add(name)
    if (net / name / "device").exists():
        return True
    return any(
        _on_card(net, low.name.removeprefix("lower_"), seen)
        for low in (net / name).glob("lower_*")
    )


def published_ipv4(
    own: list[str], default_route: str | None, sys_root: Path = Path("/sys")
) -> list[str]:
    """The subset of ``own`` to announce.

    ``own`` is every address of this host, ``default_route`` the one the
    default route leaves from. Without any card (inside a container, on macOS)
    the default-route address alone is returned, or nothing without one.
    """
    fallback = [default_route] if default_route else []
    try:
        import ifaddr
    except ImportError:
        return fallback

    net = sys_root / "class" / "net"
    by_name: dict[str, list[str]] = {}
    for adapter in ifaddr.get_adapters():
        # "eth0:1" is an address label on eth0, not another interface.
        name = adapter.name.split(":")[0]
        by_name.setdefault(name, []).extend(
            e.ip for e in adapter.ips if isinstance(e.ip, str) and e.ip in own
        )

    found: list[str] = []
    for name, ips in by_name.items():
        if not _on_card(net, name, set()):
            continue
        # A port of an addressed bridge is on the bridge's network already.
        master = net / name / "master"
        if master.exists() and by_name.get(master.resolve().name):
            continue
        found.extend(ips)
    found.sort(key=own.index)
    return found or fallback


def same_network(ip_a: str, ip_b: str) -> bool:
    """True when ``ip_b`` lies in the subnet of this host's address ``ip_a``."""
    try:
        import ifaddr
    except ImportError:
        return False
    for adapter in ifaddr.get_adapters():
        for entry in adapter.ips:
            if entry.ip == ip_a:
                net = ipaddress.ip_network(
                    f"{ip_a}/{entry.network_prefix}", strict=False
                )
                return ipaddress.ip_address(ip_b) in net
    return False


def hear_only_own_card(zc, ip: str) -> bool:
    """Stop the responder for one card from answering another card's queries.

    zeroconf's listener is a wildcard socket, and Linux hands it multicast
    from every interface any socket on the port joined, so the responder for
    one card could send its address to a querier on another. Binding the
    listener to the card's device prevents that (unprivileged since Linux
    5.7). Call right after the ``AsyncZeroconf`` is built, before the event
    loop adopts its sockets. False when the listener could not be bound.
    """
    engine = getattr(getattr(zc, "zeroconf", None), "engine", None)
    sock = getattr(engine, "_listen_socket", None)
    if sock is None or sys.platform != "linux":
        return True
    try:
        import ifaddr

        for adapter in ifaddr.get_adapters():
            if any(entry.ip == ip for entry in adapter.ips):
                device = adapter.name.split(":")[0].encode()
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, device)
                return True
        logger.warning("mDNS: no interface holds %s any more", ip)
    except (ImportError, OSError) as exc:
        logger.warning("mDNS: could not bind the listener to its card: %s", exc)
    return False
