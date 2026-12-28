"""``port-off`` / ``port-on``: the switch of a cable port that NetworkManager does not run.

The old configuration is not rewritten. Off is remembered in a mark file and applied again at every
start: ifupdown is stopped by a pre-up hook, systemd-networkd by its own "always down" setting, and
anything else by taking the link down after the start.
"""

import re

import files

OFF = "var/lib/taos/network/off"
HOOK = "etc/network/if-pre-up.d/taos-port-off"
HOOK_TEXT = f"""#!/bin/sh
# Written by taos-network: a port switched off stays off. ifup stops here for it.
[ ! -e "/{OFF}/$IFACE" ]
"""
NETWORKD = "etc/systemd/network/00-taos-off-{}.network"


def real_cable_port(iface: str) -> str:
    """Why this is not a port the switch may touch, or ""."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,15}", iface) or iface.startswith(("-", ".")):
        return "not an interface name"
    port = files.path(f"sys/class/net/{iface}")
    if not (port / "device").exists() or files.text(f"sys/class/net/{iface}/type").strip() != "1":
        return "not a real network port"
    if (port / "wireless").exists():
        return "a Wi-Fi card, not a cable port"
    return ""


def _networkd() -> bool:
    return any(any(files.path(d).glob("*.network")) for d in ("etc/systemd/network", "run/systemd/network"))


def off(iface: str) -> int:
    files.make_dir(OFF)
    files.atomic_write(f"{OFF}/{iface}", b"")
    if files.path("etc/network/interfaces").is_file():
        files.atomic_write(HOOK, HOOK_TEXT.encode(), 0o755)
        files.run("ifdown", iface, timeout=60)
        files.run("systemctl", "stop", f"ifup@{iface}.service", f"taos-ifup-{iface}.service", timeout=60)
    if _networkd():
        files.atomic_write(NETWORKD.format(iface),
                           f"[Match]\nName={iface}\n\n[Link]\nActivationPolicy=always-down\n".encode())
        files.run("networkctl", "reload")
        files.run("networkctl", "down", iface)
    return 0 if files.run("ip", "link", "set", "dev", iface, "down")[0] == 0 else 1


def on(iface: str) -> int:
    files.remove(f"{OFF}/{iface}")
    if files.path(NETWORKD.format(iface)).exists():
        files.remove(NETWORKD.format(iface))
        files.run("networkctl", "reload")
    if files.run("ip", "link", "set", "dev", iface, "up")[0] != 0:
        return 1
    if files.path("etc/network/interfaces").is_file() and iface in _ifupdown_ports():
        unit = f"taos-ifup-{iface}"
        if files.path("run/systemd/system").is_dir():
            files.run("systemctl", "reset-failed", f"{unit}.service")
            files.run("systemd-run", f"--unit={unit}", "--no-block", "--property=Type=oneshot",
                      "--property=RemainAfterExit=yes", "ifup", iface, timeout=30)
        else:
            files.run("ifup", iface, timeout=60)
    if _networkd():
        return 0 if files.run("networkctl", "up", iface)[0] == 0 else 1
    return 0


def _ifupdown_ports() -> list:
    """The ports ifupdown starts by itself."""
    return (files.run("ifquery", "--list")[1] + files.run("ifquery", "--list", "--allow", "hotplug")[1]).split()


def main(command: str, args: list) -> int:
    if command == "ports-apply":
        for mark in files.path(OFF).glob("*"):
            if not real_cable_port(mark.name):
                files.run("ip", "link", "set", "dev", mark.name, "down")
        return 0
    if len(args) != 1:
        files.log(f"{command} takes exactly one port")
        return 2
    reason = real_cable_port(args[0])
    if reason:
        files.log(f"{command} refused for {args[0]!r}: {reason}")
        return 2
    files.log(f"{command} {args[0]}")
    return (off if command == "port-off" else on)(args[0])
