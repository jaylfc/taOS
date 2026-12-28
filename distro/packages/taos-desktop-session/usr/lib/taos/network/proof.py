"""After the start: does NetworkManager run the port as well as the old way did? If not, go back.

Proof: the addresses, the default route, a fresh answer of the gateway and, where there was a name
server, an answer from a name server itself. Never anything from the internet.
"""

import ipaddress
import os
import socket
import struct
import time

import files
import journal

SECONDS = float(os.environ.get("TAOS_VERIFY_SECONDS") or 90)
PAUSE = 0.5 if SECONDS < 10 else 3


def _name_server_answers() -> bool:
    """A query sent to each server in resolv.conf itself: no resolver library, no cache in between."""
    query = struct.pack("!HHHHHH", os.getpid() & 0xFFFF, 0x0100, 1, 0, 0, 0) + b"\x00\x00\x02\x00\x01"
    port = int(os.environ.get("TAOS_DNS_PORT") or 53)
    for words in (ln.split() for ln in files.text(journal.RESOLV).splitlines()):
        if len(words) < 2 or words[0] != "nameserver":
            continue
        family = socket.AF_INET6 if ":" in words[1] else socket.AF_INET
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            sock.settimeout(min(2, SECONDS))
            try:
                sock.connect(socket.getaddrinfo(words[1], port, family, socket.SOCK_DGRAM)[0][4])
                sock.send(query)
                if sock.recv(512)[:2] == query[:2]:
                    return True
            except OSError:
                continue
    return False


def gateway_answers(iface: str, gateway: str) -> bool:
    # an entry learned earlier proves nothing: drop it, then ask
    files.run("ip", "neigh", "flush", "to", gateway, "dev", iface)
    if files.run("ping", "-I", iface, "-c", "1", "-W", "2", gateway)[0] == 0:
        return True
    out = files.run("ip", "neigh", "show", "to", gateway, "dev", iface)[1]
    return "lladdr" in out and "REACHABLE" in out


def _missing(port: dict, new: bool) -> str:
    """What the port still lacks, or "" when it is proven."""
    iface = port["iface"]
    if new:
        state = files.run("nmcli", "-g", "GENERAL.STATE,GENERAL.CON-UUID", "device", "show", iface)[1].split()
        if not state or not state[0].startswith("100") or port["uuid"] not in state:
            return "NetworkManager has not connected it"
    have = []
    for line in files.run("ip", "-o", "addr", "show", "dev", iface, "scope", "global")[1].splitlines():
        words = line.split()
        have += [ipaddress.ip_interface(words[i + 1]) for i, w in enumerate(words[:-1])
                 if w in ("inet", "inet6")]
    if any(ipaddress.ip_interface(a) not in have for a in port["addresses"]):
        return "an address is missing"
    if port["dhcp"] and not any(a.version == 4 for a in have):
        return "no address"
    if port["mtu"] and f"mtu {port['mtu']} " not in files.run("ip", "-o", "link", "show", "dev", iface)[1] + " ":
        return "the packet size differs"
    if port["dhcp"] or port["gateway"]:
        words = files.run("ip", "-4", "route", "show", "default", "dev", iface)[1].split()
        if "via" not in words:
            return "no default route"
        if not gateway_answers(iface, words[words.index("via") + 1]):
            return "the gateway does not answer"
    return ""


def _prove(ports, record, new: bool) -> str:
    end = time.monotonic() + SECONDS
    while True:
        lacking = next((f"{p['iface']}: {m}" for p in ports if (m := _missing(p, new))), "")
        if not lacking and record["nameservers"] and not _name_server_answers():
            lacking = "no name server answers"
        if not lacking or time.monotonic() >= end:
            return lacking
        time.sleep(PAUSE)


def _linked(ports):
    """The ports that can be judged now: Wi-Fi always, a cable only when something is on it."""
    for port in ports:
        if not port["wifi"]:
            files.run("ip", "link", "set", "dev", port["iface"], "up")
    end = time.monotonic() + min(10, SECONDS)
    while True:
        found = [p for p in ports
                 if p["wifi"] or files.text(f"sys/class/net/{p['iface']}/carrier").strip() == "1"]
        if len(found) == len(ports) or time.monotonic() >= end:
            return found
        time.sleep(PAUSE)


def verify() -> int:
    record = journal.load()
    if record is None or record["phase"] != "switched":
        return 0
    ports = _linked(record["ports"])
    if not ports:
        files.log("no cable link; the takeover is checked at the next start that has one")
        return 0
    judge(record, ports)
    return 0


def judge(record: dict, ports: list) -> bool:
    """Prove the new way on these ports; if it does not work, the old way comes back."""
    lacking = _prove(ports, record, new=True)
    if not lacking:
        journal.finish(record)
        files.log("the takeover works")
        return True
    files.log(f"the takeover does not work ({lacking}); going back to the old way")
    go_back(record)
    lacking = _prove(ports, record, new=False)
    if lacking:
        files.log(f"the old way does not work either ({lacking}); no judgement, the next start tries again")
    else:
        remember(record)
        files.log("the old way works; this configuration is not tried again")
    files.remove(journal.JOURNAL)
    return False


def remember(record: dict) -> None:
    files.atomic_write(journal.MARK, (record["mark"] + "\n").encode(), 0o600)


def go_back(record: dict) -> None:
    """Restore the files, make NetworkManager let go, run ifup. Works with a dead NetworkManager."""
    journal.save(record, "reverting")
    journal.restore_files(record)
    files.run("nmcli", "connection", "reload")
    files.run("nmcli", "general", "reload")
    for port in record["ports"]:
        files.run("nmcli", "device", "disconnect", port["iface"])
        files.run("nmcli", "device", "set", port["iface"], "managed", "no")
    time.sleep(PAUSE)  # NetworkManager finishes writing resolv.conf before ifup does
    journal.restore_resolv(record)
    for port in record["ports"]:
        bring_up(port["iface"])
    journal.save(record, "reverted")


def bring_up(iface: str) -> None:
    files.run("ip", "addr", "flush", "dev", iface, "scope", "global")
    if files.path("run/systemd/system").is_dir():
        # its own unit: the DHCP client ifup starts must outlive this service
        unit = f"taos-ifup-{iface}"
        files.run("systemctl", "stop", f"{unit}.service", timeout=30)
        files.run("systemctl", "reset-failed", f"{unit}.service")
        rc, _ = files.run("systemd-run", f"--unit={unit}", "--no-block", "--property=Type=oneshot",
                          "--property=RemainAfterExit=yes", "ifup", iface, timeout=30)
    else:
        rc, _ = files.run("ifup", iface, timeout=60)
    if rc != 0:
        files.log(f"ifup {iface} failed")


def undo(iface: str) -> int:
    """Root's way back by hand; it also stops the next start from taking over again."""
    records = list(journal.done().items())
    current = journal.load()
    if current is not None:
        records.append((journal.JOURNAL, current))
    found = [(path, r) for path, r in records if not iface or iface in [p["iface"] for p in r["ports"]]]
    if not found:
        return 3
    for path, record in reversed(found):
        go_back(record)
        remember(record)
        files.remove(journal.JOURNAL)
        files.remove(path)
        print(f"Restored {' '.join(p['iface'] for p in record['ports'])} to the previous network configuration.")
    return 0
