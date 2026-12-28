"""A stand-in machine for the taos-network tests: a root tree and stubbed host commands.

The stubs answer from two facts, ``new_ok`` (NetworkManager can run the port) and ``old_ok`` (ifupdown
can), and from whether the port is still written in the interfaces file.
"""

from __future__ import annotations

import hashlib
import json
import socket
import subprocess
import sys
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PKG = REPO / "distro" / "packages" / "taos-desktop-session"
CLI = PKG / "usr" / "sbin" / "taos-network"
LIB = PKG / "usr" / "lib" / "taos" / "network"

MAC = "52:54:00:12:34:56"
DUID = "00:01:00:01:32:c5:29:ff:52:54:00:12:34:56"
INSTALLER = (
    "# This file describes the network interfaces available on your system\n"
    "# and how to activate them.\n\n"
    "source /etc/network/interfaces.d/*\n\n"
    "auto lo\niface lo inet loopback\n\n"
    "# The primary network interface\n"
    "allow-hotplug enp0s1\n"
    "iface enp0s1 inet dhcp\n"
)

_STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
T = Path(@TMP@)
name = os.path.basename(sys.argv[0]); args = sys.argv[1:]
with open(T / "argv.log", "a") as f:
    f.write(" ".join([name] + args) + "\n")
facts = json.loads((T / "facts.json").read_text())
root = T / "root"
switched = list((root / "etc/NetworkManager/system-connections").glob("taos-*"))
text = (root / "etc/network/interfaces").read_text()
new = bool(switched) and "iface enp0s1 " not in text
# the old way is up only after ifup has run: at the start of the computer nothing is
ok = facts["new_ok"] if new else facts["old_ok"] and (T / "ifup-done").exists()
if name == "ifup" or (name == "systemd-run" and "ifup" in args):
    (T / "ifup-done").write_text("")
line = " ".join(args)
if name == "ip":
    if "route show default" in line and "dev" not in args:
        print("\n".join(facts["routes"]))
    elif "addr show" in line and ok:
        for a in facts["addresses"]:
            print("2: enp0s1    inet %s scope global enp0s1" % a)
    elif "route show" in line and ok and facts["gateway"]:
        print("default via %s dev enp0s1" % facts["gateway"])
    elif "link show" in line:
        print("2: enp0s1: <UP> mtu %d state UP" % facts["mtu"])
    elif "neigh show" in line and "wlo9" in args and not facts["other_ok"]:
        pass
    elif "neigh show" in line:
        flushed = (T / "flushed").exists()
        state = facts["neigh"] if flushed else "REACHABLE"
        if state and ok:
            print("%s dev enp0s1 lladdr 52:55:0a:00:02:02 %s" % (facts["gateway"], state))
    elif "neigh flush" in line or "neigh del" in line:
        (T / "flushed").write_text("")
elif name == "ping":
    if "wlo9" in args:
        sys.exit(0 if facts["other_ok"] else 1)
    sys.exit(0 if ok and facts["ping"] else 1)
elif name == "ifdown":
    (T / "ifdown-saw").write_text("stanza" if "iface %s " % args[-1] in text else "gone")
elif name == "nmcli":
    if "GENERAL.STATE" in line and ok and switched:
        print("100 (connected)")
        for p in switched:
            for l in p.read_text().splitlines():
                if l.startswith("uuid="):
                    print(l[5:])
elif name == "systemctl":
    if args[:1] == ["is-enabled"]:
        sys.exit(0 if args[-1].startswith("NetworkManager") and facts["nm_enabled"] else 1)
    if args[:1] == ["is-active"]:
        sys.exit(0 if args[-1] in facts["active_units"] else 3)
elif name == "dpkg-query":
    print("install ok installed")
'''

STUBS = ("ip", "ping", "nmcli", "ifquery", "networkctl", "systemctl", "systemd-run", "udevadm", "apt-mark",
         "dpkg-query", "ifup", "ifdown", "apt-get", "logger")


class DnsServer:
    """Answers every query with an empty reply while ``on`` returns True."""

    def __init__(self, on):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.on = on
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                data, peer = self.sock.recvfrom(512)
            except OSError:
                return
            if self.on():
                self.sock.sendto(data[:2] + b"\x81\x80" + data[4:], peer)


class Machine:
    def __init__(self, tmp: Path, interfaces: str = INSTALLER, iface: str = "enp0s1"):
        self.tmp, self.root = tmp, tmp / "root"
        self.bin = tmp / "bin"
        self.iface = iface
        self.facts = {"new_ok": True, "old_ok": True, "addresses": ["192.0.2.15/24"],
                      "gateway": "192.0.2.2", "mtu": 1500, "ping": True, "neigh": "REACHABLE",
                      "nm_enabled": True, "active_units": ["NetworkManager.service"], "dns": "both",
                      "routes": [], "other_ok": True}
        self.save()
        self.bin.mkdir()
        stub = self.bin / "_stub"
        stub.write_text(_STUB.replace("@TMP@", repr(str(tmp))).replace("/usr/bin/env python3", sys.executable))
        stub.chmod(0o755)
        for name in STUBS:
            (self.bin / name).symlink_to(stub)
        for d in ("etc/network/interfaces.d", "etc/NetworkManager/conf.d",
                  "etc/NetworkManager/system-connections", "var/lib/taos/network", "run/network"):
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self.write("etc/network/interfaces", interfaces)
        self.write("etc/resolv.conf", "nameserver 127.0.0.1\n")
        self.port_dir(iface)
        self.write("usr/sbin/dhcpcd", "")
        self.write("etc/dhcpcd.conf", "hostname\nduid\npersistent\nslaac private\n")
        self.write("var/lib/dhcpcd/duid", DUID + "\n")
        self.dns = DnsServer(self._dns_up)

    def _dns_up(self) -> bool:
        switched = list((self.root / "etc/NetworkManager/system-connections").glob("taos-*"))
        new = bool(switched) and f"iface {self.iface} " not in self.read("etc/network/interfaces")
        want = self.facts["dns"]
        return want == "both" or (want == "new" and new) or (want == "old" and not new)

    def save(self):
        (self.tmp / "facts.json").write_text(json.dumps(self.facts))

    def set(self, **facts):
        self.facts.update(facts)
        self.save()

    def write(self, rel: str, text: str, mode: int | None = None) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        if mode is not None:
            p.chmod(mode)
        return p

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text()

    def port_dir(self, name: str, wireless: bool = False, carrier: str = "1", mac: str = MAC):
        d = self.root / "sys/class/net" / name
        (d / "device").mkdir(parents=True, exist_ok=True)
        (d / "address").write_text(mac + "\n")
        (d / "type").write_text("1\n")
        (d / "carrier").write_text(carrier + "\n")
        if wireless:
            (d / "wireless").mkdir(exist_ok=True)

    def env(self) -> dict:
        return {"PATH": f"{self.bin}:/usr/bin:/bin", "TAOS_ROOT": str(self.root),
                "TAOS_VERIFY_SECONDS": "1", "TAOS_DNS_PORT": str(self.dns.port)}

    def running(self, *routes) -> None:
        """The computer is up, the old way has the port, and these are the default routes."""
        (self.tmp / "ifup-done").write_text("")
        self.set(routes=list(routes))

    def done(self) -> list:
        return sorted(p.name for p in (self.root / "var/lib/taos/network/adopt").glob("done-*.json"))

    def run(self, *args) -> subprocess.CompletedProcess:
        (self.tmp / "flushed").unlink(missing_ok=True)
        if args == ("adopt",):  # a new start of the computer
            (self.tmp / "ifup-done").unlink(missing_ok=True)
        return subprocess.run(["sh", str(CLI), *args], env=self.env(),
                              capture_output=True, text=True, timeout=120)

    def calls(self) -> list[str]:
        p = self.tmp / "argv.log"
        return p.read_text().splitlines() if p.exists() else []

    def profile(self, name: str | None = None) -> Path:
        return self.root / "etc/NetworkManager/system-connections" / (
            name or f"taos-cable-{self.iface}.nmconnection")

    def tree(self) -> dict:
        """Every file under the root with its content hash and mode."""
        out = {}
        for p in sorted(self.root.rglob("*")):
            rel = str(p.relative_to(self.root))
            if p.is_file() and not rel.startswith("var/lib/taos/network"):
                out[rel] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode & 0o777)
        return out

    def journal(self) -> dict | None:
        p = self.root / "var/lib/taos/network/adopt/journal.json"
        return json.loads(p.read_text()) if p.exists() else None

    def mark(self) -> bool:
        return (self.root / "var/lib/taos/network/adopt/mark").exists()
