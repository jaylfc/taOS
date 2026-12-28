"""Who the old DHCP client said it was, so NetworkManager says the same and the address stays.

ifupdown uses dhclient when it is installed and dhcpcd otherwise. Measured on Debian 13: both send
``ff`` + IAID + DUID, NetworkManager by default sends the hardware address.
"""

import re

import files


def _exists(*names) -> bool:
    return any(files.path(n).exists() for n in names)


def _hex(data: bytes) -> str:
    return ":".join(f"{b:02x}" for b in data)


def _value(token: str):
    """A client identifier as the config files write it: colon hex, or a string sent as it is."""
    token = token.strip()
    if re.fullmatch(r"(?:[0-9a-fA-F]{1,2}:)+[0-9a-fA-F]{1,2}", token):
        return ":".join(p.zfill(2).lower() for p in token.split(":"))
    if len(token) >= 2 and token[0] == token[-1] == '"':
        token = token[1:-1]
    return _hex(token.encode()) if token else None


def _quoted_bytes(body: str) -> bytes:
    """dhclient's lease-file string: octal escapes, backslash escapes, the rest as it stands."""
    return re.sub(rb"\\([0-7]{3}|.)",
                  lambda m: bytes([int(m[1], 8)]) if len(m[1]) == 3 else m[1],
                  body.encode("latin-1"))


def _lines(rel: str):
    return [ln.strip() for ln in files.text(rel).splitlines() if ln.strip() and not ln.strip().startswith("#")]


def _dhclient(iface: str, iaid: bytes) -> dict:
    for line in _lines("etc/dhcp/dhclient.conf"):
        match = re.match(r"send\s+dhcp-client-identifier\s+(.*?);", line)
        if match:
            value = match[1].strip()
            return {"client_id": "mac" if value.endswith("hardware") else _value(value)}
    for name in (f"var/lib/dhcp/dhclient6.{iface}.leases", f"var/lib/dhcp/dhclient.{iface}.leases"):
        match = re.search(r'^default-duid "((?:[^"\\]|\\.)*)";', files.read(name).decode("latin-1")
                          if files.read(name) else "", re.M)
        if match:
            duid = _quoted_bytes(match[1])
            return {"client_id": _hex(b"\xff" + iaid + duid), "duid": _hex(duid)}
    return {}


def _dhcpcd(mac: str, iaid: bytes) -> dict:
    options = {}
    for line in _lines("etc/dhcpcd.conf"):
        key, _, value = line.partition(" ")
        options[key] = value.strip()
    if "iaid" in options and options["iaid"].isdigit():
        iaid = int(options["iaid"]).to_bytes(4, "big")
    found = {"iaid": int.from_bytes(iaid, "big"),
             "slaac": "stable-privacy" if options.get("slaac", "").startswith("private") else "eui64"}
    duid = _value(files.text("var/lib/dhcpcd/duid").strip())
    if duid and re.fullmatch(r"(?:[0-9a-f]{2}:)+[0-9a-f]{2}", files.text("var/lib/dhcpcd/duid").strip().lower()):
        found["duid"] = duid
    if "duid" in options:
        if "duid" in found:
            found["client_id"] = _hex(b"\xff" + iaid) + ":" + found["duid"]
    elif options.get("clientid"):
        found["client_id"] = _value(options["clientid"])
    else:
        found["client_id"] = f"01:{mac}"
    return found


def identity(iface: str, mac: str) -> dict:
    """client_id (IPv4), duid and iaid (IPv6), slaac address mode. A missing key could not be read."""
    iaid = bytes(int(p, 16) for p in mac.split(":")[-4:])
    base = {"iaid": int.from_bytes(iaid, "big"), "slaac": "eui64"}
    if _exists("usr/sbin/dhclient", "sbin/dhclient"):
        base.update(_dhclient(iface, iaid))
    elif _exists("usr/sbin/dhcpcd", "sbin/dhcpcd"):
        base.update(_dhcpcd(mac, iaid))
    return base
