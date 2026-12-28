"""The parsing half of ``take-cable``: check the stanza and lay the new files out for the shell."""

import sys
from pathlib import Path

import files
import ifupdown
import oldclient
import profile


def parse_cable(iface: str, out: str) -> int:
    config = ifupdown.Config()
    try:
        if iface not in config.ports():
            raise ifupdown.Refused("no ifupdown stanza found")
        plan = config.plan(iface, need_auto=False)
        if plan["inet"] != "dhcp" or plan["inet6"] or plan["ssid"] is not None:
            raise ifupdown.Refused("unsupported stanza: take-cable understands a DHCP cable only")
    except ifupdown.Refused as exc:
        print(f"taos-network: {iface}: {exc}", file=sys.stderr)
        return 1
    old = oldclient.identity(iface, files.text(f"sys/class/net/{iface}/address").strip() or "00:00:00:00:00:00")
    if not files.text(f"sys/class/net/{iface}/address").strip():
        old = {"slaac": "eui64"}
    if not old.get("client_id"):
        files.log(f"{iface}: could not read what the old DHCP client sent; the address may change")
    dest = Path(out)
    (dest / "profile.nmconnection").write_text(profile.render(plan, old))
    (dest / "uuid").write_text(profile.ident(plan) + "\n")
    manifest = []
    for i, (rel, (new, removed)) in enumerate(config.without([iface]).items()):
        (dest / f"new-{i}").write_bytes(new)
        (dest / f"removed-{i}").write_bytes(removed)
        manifest.append(f"{i}\t{files.path(rel)}\n")
    (dest / "manifest").write_text("".join(manifest))
    return 0
