"""One NetworkManager keyfile from what the port's stanzas said."""

import uuid


def name(plan: dict) -> str:
    return f"taos-{'wifi' if plan['ssid'] is not None else 'cable'}-{plan['iface']}"


def ident(plan: dict) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, name(plan)))


def _escape(value: str) -> str:
    value = value.replace("\\", "\\\\")
    return "\\s" + value[1:] if value.startswith(" ") else value


def _addresses(cidrs, gateway):
    return [f"address{i}={c}{',' + gateway if gateway and i == 1 else ''}" for i, c in enumerate(cidrs, 1)]


def _resolvers(plan, v6: bool):
    servers = [s for s in plan["dns"] if (":" in s) is v6]
    out = [f"dns={';'.join(servers)};"] if servers else []
    if plan["search"] and servers:
        out.append(f"dns-search={';'.join(plan['search'])};")
    return out


def render(plan: dict, old: dict) -> str:
    wifi = plan["ssid"] is not None
    out = ["[connection]", f"id={name(plan)}", f"uuid={ident(plan)}",
           f"type={'wifi' if wifi else 'ethernet'}", f"interface-name={plan['iface']}",
           # before anything NetworkManager would make itself, and never give up: the old client did not
           "autoconnect-priority=100", "autoconnect-retries=0", ""]
    mtu = [f"mtu={plan['mtu']}"] if plan["mtu"] else []
    if wifi:
        ssid = "".join(f"{b};" for b in plan["ssid"].encode("utf-8", "surrogateescape"))
        out += ["[wifi]", f"ssid={ssid}", "mode=infrastructure", *mtu, "",
                "[wifi-security]", "key-mgmt=wpa-psk", f"psk={_escape(plan['psk'])}", ""]
    elif mtu:
        out += ["[ethernet]", *mtu, ""]

    extra4 = [c for c in plan["extra"] if ":" not in c]
    static = plan["inet"] == "static"
    out += ["[ipv4]", f"method={'manual' if static else 'auto'}"]
    out += _addresses(plan["addresses"] + extra4, plan["gateway"])
    out += _resolvers(plan, False)
    if plan.get("metric") is not None:
        out.append(f"route-metric={plan['metric']}")
    if not static and old.get("client_id"):
        out.append(f"dhcp-client-id={old['client_id']}")

    extra6 = [c for c in plan["extra"] if ":" in c]
    method = {"static": "manual", "dhcp": "dhcp"}.get(plan["inet6"], "auto")
    out += ["", "[ipv6]", f"method={method}"]
    out += _addresses(plan["addresses6"] + extra6, plan["gateway6"])
    out += _resolvers(plan, True)
    if method != "manual":
        # the old DHCP client made the SLAAC address only where it ran; elsewhere the kernel did
        out.append(f"addr-gen-mode={old['slaac'] if plan['inet'] == 'dhcp' else 'eui64'}")
        if old.get("duid"):
            out += [f"dhcp-duid={old['duid']}", f"dhcp-iaid={old['iaid']}"]
    return "\n".join(out) + "\n"
