"""At the start of the computer, before any network tool runs: move the installer's ports.

Files only. Nothing is connected yet, so nothing is brought up or down here. Order: journal, profiles,
NetworkManager's own config, and last the interfaces file, so a power cut at any point leaves one of
the two ways able to run the port and the next start finds the journal first.
"""

import os

import files
import ifupdown
import journal
import oldclient
import ports as port_switch
import profile


def reconcile() -> str:
    """Finish or undo what an earlier start left half done. Returns "stop" when nothing else may run."""
    for folder in ("etc/network", "etc/network/interfaces.d", journal.CONNECTIONS, journal.DIR):
        for left in files.path(folder).glob(".*.taos-tmp"):
            left.unlink()
    record = journal.load()
    if record is None:
        return ""
    phase = record["phase"]
    if phase == "proven":  # cut between putting the record aside and removing the journal
        journal.finish(record)
        return ""
    if phase == "planned":
        if all(journal.sha(files.read(rel) or b"") == f["new"] for rel, f in record["files"].items()):
            journal.save(record, "switched")
            return "stop"
        files.log("an earlier takeover was cut short; putting the old files back")
        _put_back(record)
        return ""
    if phase in ("reverting", "reverted"):
        _put_back(record)
    return "stop"


def _put_back(record: dict) -> None:
    journal.restore_files(record)
    files.remove(journal.JOURNAL)
    # udev may have looked for the port before its stanza was back. ifup@ acts on allow-hotplug ports only,
    # and runs after this service: without it the port would stay down until the next start.
    for port in record["ports"]:
        files.run("systemctl", "start", "--no-block", f"ifup@{port['iface']}.service")


def _live(iface: str) -> bool:
    """Something already runs the port: this is not the start of the computer."""
    if any(line.split("=")[0] == iface for line in files.text("run/network/ifstate").split()):
        return True
    if files.run("systemctl", "is-active", "--quiet", f"ifup@{iface}.service")[0] == 0:
        return True
    return "inet" in files.run("ip", "-o", "addr", "show", "dev", iface, "scope", "global")[1]


def _other_tool() -> str:
    if any(files.path("etc/netplan").glob("*.y*ml")):
        return "netplan"
    for folder in ("etc/systemd/network", "run/systemd/network"):
        if any(files.path(folder).glob("*.network")):
            return "systemd-networkd"
    for line in files.text("etc/dhcpcd.conf").splitlines():
        if line.split()[:1] in (["interface"], ["static"], ["profile"]):
            return "settings of its own in dhcpcd.conf"
    conf = files.text(journal.CONF)
    if conf and not conf.startswith("# Managed by taos-network.") and not conf.startswith("# Shipped by"):
        return "a NetworkManager config file of your own"
    if files.run("systemctl", "is-enabled", "--quiet", "NetworkManager.service")[0] != 0:
        return "NetworkManager not being enabled"
    return ""


def _nameservers(text: str) -> list:
    return [w[1] for w in (ln.split() for ln in text.splitlines()) if len(w) > 1 and w[0] == "nameserver"]


def candidates(config, at_start: bool = True) -> list:
    """The ports that can be moved; every other one is logged with the reason."""
    plans = []
    for iface in config.ports():
        device = files.path(f"sys/class/net/{iface}")
        if not (device / "device").exists() or files.text(f"sys/class/net/{iface}/type").strip() != "1":
            continue
        if files.path(f"{journal.STATE}/off/{iface}").exists():
            files.log(f"{iface} is switched off; it stays as it is")
            continue
        try:
            plan = config.plan(iface)
            if (device / "wireless").exists() != (plan["ssid"] is not None):
                raise ifupdown.Refused("Wi-Fi settings and the kind of port do not match")
        except ifupdown.Refused as exc:
            files.log(f"{iface} stays as it is: {exc}")
            continue
        if at_start and _live(iface):
            files.log(f"{iface} is already running; it is moved at the next start")
            continue
        plans.append(plan)
    return plans


def ready(conf_command):
    """The interfaces file, when a takeover may be made at all, else None."""
    if journal.load() is not None or not files.path(ifupdown.MAIN).is_file():
        return None
    reason = _other_tool()
    if reason:
        files.log(f"the network stays as it is because of {reason}")
        return None
    files.run("udevadm", "settle", "--timeout=20", timeout=25)
    return ifupdown.Config()


def keep_network_manager() -> None:
    """Removing the desktop package must not take the tool that runs the network with it."""
    if files.run("apt-mark", "manual", "network-manager", "wpasupplicant", timeout=30)[0] != 0:
        files.log("could not mark NetworkManager as wanted yet")


def commit(config, plans, conf_command, before_write=None, after_fail=None):
    """Journal, profiles, config, then the old file. The record, or None when nothing was changed.

    A live handover passes ``before_write`` (the old tool lets go) and ``after_fail`` (it takes over again).
    """
    if not plans:
        return None
    ifaces = [p["iface"] for p in plans]
    changes = config.without(ifaces)
    mark = journal.sha(b"".join(changes[rel][1] for rel in sorted(changes)))
    if files.text(journal.MARK).strip() == mark:
        files.log("this configuration did not work through NetworkManager before; it stays as it is")
        return None

    resolv = None if os.path.islink(files.path(journal.RESOLV)) else files.read(journal.RESOLV)
    working = _nameservers(files.text(journal.RESOLV))
    ports, profiles = [], {}
    for plan in plans:
        iface = plan["iface"]
        if plan["inet"] == "static":
            # what resolves names today is resolv.conf, whether or not the dns- lines say the same
            plan["dns"] = working or plan["dns"]
            search = [w for ln in files.text(journal.RESOLV).splitlines() if ln.startswith("search ")
                      for w in ln.split()[1:]]
            plan["search"] = search or plan["search"]
        old = oldclient.identity(iface, files.text(f"sys/class/net/{iface}/address").strip())
        if plan["inet"] == "dhcp" and not old.get("client_id"):
            files.log(f"{iface}: could not read what the old DHCP client sent; the address may change")
        plan["old"] = old
        ports.append({"iface": iface, "profile": profile.name(plan), "uuid": profile.ident(plan),
                      "wifi": plan["ssid"] is not None, "dhcp": plan["inet"] == "dhcp",
                      "addresses": plan["addresses"] + plan["addresses6"] + plan["extra"],
                      "gateway": plan["gateway"], "mtu": plan["mtu"]})

    for plan in plans:
        # keep what was live: ifupdown ignores "mtu" in a dhcp stanza, so the profile leaves the port's own
        if plan["inet"] == "dhcp" and plan["inet6"] != "static":
            plan["mtu"] = None
        profiles[profile.name(plan)] = profile.render(plan, plan.pop("old")).encode("utf-8", "surrogateescape")
    for port, plan in zip(ports, plans):
        port["mtu"] = plan["mtu"]

    keep_network_manager()
    record = {
        "ports": ports, "mark": mark, "resolv": journal.pack(resolv),
        "nameservers": bool(working), "conf": journal.pack(files.read(journal.CONF)),
        "files": {rel: {"orig": journal.pack(files.read(rel)), "new": journal.sha(new),
                        "removed": journal.pack(removed)} for rel, (new, removed) in changes.items()},
    }
    journal.save(record, "planned")
    try:
        if before_write:
            before_write(ifaces)  # a live handover: the old tool lets go while its settings are still there
        for prof, data in profiles.items():
            files.atomic_write(f"{journal.CONNECTIONS}/{prof}.nmconnection", data, 0o600)
        journal.set_taken(journal.taken() + [i for i in ifaces if i not in journal.taken()])
        if conf_command() != 0:
            raise OSError("could not write the NetworkManager config")
        for rel, (new, _) in changes.items():
            files.atomic_write(rel, new)
        journal.save(record, "switched")
    except OSError as exc:
        files.log(f"{exc}; the network stays as it is")
        journal.restore_files(record)
        files.remove(journal.JOURNAL)
        if after_fail:
            after_fail(ifaces)
        return None
    return record


def adopt(conf_command) -> int:
    """At the start of the computer."""
    if reconcile() == "stop":
        return 0
    if journal.done():
        keep_network_manager()
    config = ready(conf_command)
    if config is None:
        return 0
    record = commit(config, candidates(config), conf_command)
    if record:
        names = " ".join(p["iface"] for p in record["ports"])
        files.log(f"NetworkManager runs {names} from this start; it is checked after the start")
    return 0


def release() -> int:
    """The package is being removed: keep a proven takeover, put an unproven one back (files only)."""
    record = journal.load()
    if record is not None and record["phase"] != "proven":
        journal.restore_files(record)
        files.remove(journal.JOURNAL)
    # without this package no switch can turn a port back on
    for mark in files.path(f"{journal.STATE}/off").glob("*"):
        files.remove(port_switch.NETWORKD.format(mark.name))
        mark.unlink()
    files.remove(port_switch.HOOK)
    return 0
