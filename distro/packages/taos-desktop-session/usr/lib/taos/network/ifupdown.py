"""Reads /etc/network/interfaces the way the installers write it, and says which ports can be moved.

Strict on purpose: a line that is not understood means the port is left alone. Error texts name the
option, never its value, because a value can be a Wi-Fi password.
"""

import fnmatch
import glob
import ipaddress
import os
import re

import files

MAIN = "etc/network/interfaces"
TOP = {"iface", "auto", "mapping", "source", "source-directory", "no-auto-down", "no-scripts",
       "rename", "template"}
ADD_ADDRESS = re.compile(
    r"^(?:/usr/sbin/|/sbin/)?ip\s+(?:addr|address)\s+add\s+(\S+)\s+dev\s+(\S+)(?:\s*\|\|\s*true)?$")
METHODS = {"inet": {"dhcp", "static"}, "inet6": {"auto", "dhcp", "static"}}


class Refused(Exception):
    pass


def _is_top(word: str) -> bool:
    return word in TOP or word.startswith("allow-")


def _words(line: str):
    stripped = line.strip()
    return [] if not stripped or stripped.startswith("#") else stripped.split()


class Config:
    def __init__(self):
        self.lines = {}     # relative path -> list of lines with their endings
        self.stanzas = []   # dicts: iface, family, method, file, at, options [(key, value, at)]
        self._load(MAIN)

    def _load(self, rel: str) -> None:
        data = files.read(rel)
        if rel in self.lines or data is None:
            return
        self.lines[rel] = data.decode("utf-8", "surrogateescape").splitlines(keepends=True)
        stanza = None
        for at, line in enumerate(self.lines[rel]):
            words = _words(line)
            if not words:
                continue
            if not _is_top(words[0]):
                if stanza is not None:
                    key, _, value = line.strip().partition(" ")
                    stanza["options"].append((key.split("\t")[0], line.strip()[len(words[0]):].strip(), at))
                continue
            stanza = None
            if words[0] == "iface" and len(words) >= 2:
                stanza = {"iface": words[1], "family": words[2] if len(words) > 2 else "",
                          "method": words[3] if len(words) > 3 else "", "extra": words[4:],
                          "file": rel, "at": at, "options": []}
                self.stanzas.append(stanza)
            elif words[0] in ("source", "source-directory"):
                for pattern in words[1:]:
                    self._source(words[0], pattern)

    def _source(self, keyword: str, pattern: str) -> None:
        base = files.path("etc/network")
        full = files.path(pattern) if pattern.startswith("/") else base / pattern
        if keyword == "source-directory":
            found = [p for p in glob.glob(str(full / "*"))
                     if re.fullmatch(r"[A-Za-z0-9_-]+", os.path.basename(p))]
        else:
            found = glob.glob(str(full))
        for name in sorted(found):
            if os.path.isfile(name):
                self._load(os.path.relpath(name, files.root()))

    def ports(self):
        return sorted({s["iface"] for s in self.stanzas if s["family"] in METHODS and s["iface"] != "lo"})

    def _own_lines(self, iface: str):
        """(file, line number) of every line that belongs to this port."""
        own = set()
        for s in self.stanzas:
            if s["iface"] == iface:
                own.add((s["file"], s["at"]))
                own.update((s["file"], at) for _, _, at in s["options"])
        for rel, lines in self.lines.items():
            for at, line in enumerate(lines):
                words = _words(line)
                if words and (words[0] == "auto" or words[0].startswith("allow-")) and iface in words[1:]:
                    own.add((rel, at))
        return own

    def _starts_by_itself(self, iface: str) -> bool:
        return any(w and w[0] in ("auto", "allow-auto", "allow-hotplug") and iface in w[1:]
                   for lines in self.lines.values() for w in map(_words, lines))

    def _check_references(self, iface: str) -> None:
        own = self._own_lines(iface)
        for rel, lines in self.lines.items():
            for at, line in enumerate(lines):
                words = _words(line)
                if not words:
                    continue
                if words[0] == "mapping" and any(fnmatch.fnmatch(iface, p) for p in words[1:]):
                    raise Refused("a mapping stanza matches it")
                if words[0].replace("_", "-") == "bridge-ports" and {"all", "regex"} & set(words[1:]):
                    raise Refused("a bridge takes ports by pattern")
                if (rel, at) not in own and any(
                        w == iface or w.startswith((iface + ".", iface + ":")) for w in words):
                    raise Refused(f"another stanza uses it ({words[0]})")

    def plan(self, iface: str, need_auto: bool = True) -> dict:
        """What the port's stanzas say, or Refused."""
        self._check_references(iface)
        if need_auto and not self._starts_by_itself(iface):
            raise Refused("it is not started by itself")
        mine = [s for s in self.stanzas if s["iface"] == iface]
        families = [s["family"] for s in mine]
        if families.count("inet") != 1 or families.count("inet6") > 1 or len(families) > 2:
            raise Refused("not one IPv4 stanza and at most one IPv6 stanza")
        plan = {"iface": iface, "mtu": None, "inet": None, "inet6": None, "ssid": None, "psk": None,
                "addresses": [], "addresses6": [], "gateway": None, "gateway6": None, "dns": [],
                "search": [], "extra": []}
        for stanza in mine:
            family, method = stanza["family"], stanza["method"]
            if family not in METHODS or method not in METHODS[family] or stanza["extra"]:
                raise Refused(f"iface line not understood ({family} {method})")
            plan[family] = method
            self._options(plan, stanza)
        if (plan["psk"] is None) != (plan["ssid"] is None):
            raise Refused("Wi-Fi without both a name and a password")
        return plan

    def _options(self, plan: dict, stanza: dict) -> None:
        family, static = stanza["family"], stanza["method"] == "static"
        address, netmask = [], None
        for key, value, _ in stanza["options"]:
            if key == "mtu" and value.isdigit() and 68 <= int(value) <= 65535:
                plan["mtu"] = int(value)
            elif key in ("post-up", "up"):
                match = ADD_ADDRESS.match(value)
                if not match or match.group(2) != plan["iface"] or "/" not in match.group(1):
                    # the value is not named: such a line can hold a token or a password
                    raise Refused(f"cannot take over a '{key}' line: only 'ip addr add ADDRESS/N dev "
                                  f"{plan['iface']}' can be carried")
                plan["extra"].append(_cidr(match.group(1)))
            elif static and key == "address":
                address.append(value)
            elif static and key == "netmask":
                netmask = value
            elif static and key == "gateway":
                plan["gateway" if family == "inet" else "gateway6"] = _ip(value)
            elif static and key == "dns-nameservers":
                plan["dns"] += [_ip(v) for v in value.split()]
            elif static and key in ("dns-search", "dns-domain"):
                plan["search"] += value.split()
            elif key in ("wpa-ssid", "wpa-psk"):
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    value = value[1:-1]
                plan["ssid" if key == "wpa-ssid" else "psk"] = value
            else:
                raise Refused(f"option not understood ({key})")
        if not static:
            return
        for value in address:
            if "/" not in value:
                if netmask is None:
                    raise Refused("address without a prefix or netmask")
                value = f"{value}/{_prefix(netmask)}"
            plan["addresses" if family == "inet" else "addresses6"].append(_cidr(value))
        if not address:
            raise Refused("static without an address")

    def without(self, ifaces) -> dict:
        """path -> (new content, the lines taken out) for the files that change."""
        out = {}
        for rel, lines in self.lines.items():
            drop = set()
            for iface in ifaces:
                drop.update(at for f, at in self._own_lines(iface) if f == rel)
            if not drop:
                continue
            new, removed = [], []
            for at, line in enumerate(lines):
                words = _words(line)
                if at not in drop:
                    new.append(line)
                elif words[0] == "auto" or words[0].startswith("allow-"):
                    removed.append(f"{words[0]} {' '.join(w for w in words[1:] if w in ifaces)}\n")
                    rest = [w for w in words[1:] if w not in ifaces]
                    if rest:
                        new.append(f"{words[0]} {' '.join(rest)}\n")
                else:
                    removed.append(line.rstrip("\r\n") + "\n")
            encode = lambda parts: "".join(parts).encode("utf-8", "surrogateescape")
            out[rel] = (encode(new), encode(removed))
        return out


def _ip(value: str) -> str:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        raise Refused("not an IP address") from None


def _cidr(value: str) -> str:
    try:
        return ipaddress.ip_interface(value).with_prefixlen
    except ValueError:
        raise Refused("not an address with a prefix") from None


def _prefix(netmask: str) -> int:
    if netmask.isdigit():
        return int(netmask)
    try:
        return ipaddress.ip_network(f"0.0.0.0/{netmask}").prefixlen
    except ValueError:
        raise Refused("netmask not understood") from None
