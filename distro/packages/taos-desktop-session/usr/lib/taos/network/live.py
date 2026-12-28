"""The handover while the computer runs: only where nothing a person uses can be cut.

A port with no cable moves at once. A port in use moves when another connection carries the default
route and its gateway answers. The only connection waits for the next start, except as the last step
of an installation (``--finish-install``), when nobody is using the machine yet. Same proof and same
way back as at the start.
"""

import time

import adopt
import files
import journal
import proof


def _default_routes() -> list:
    """(metric, device, gateway), the preferred first."""
    found = []
    for line in files.run("ip", "-4", "route", "show", "default")[1].splitlines():
        words = line.split()
        if "dev" in words and "via" in words:
            metric = int(words[words.index("metric") + 1]) if "metric" in words else 0
            found.append((metric, words[words.index("dev") + 1], words[words.index("via") + 1]))
    return sorted(found)


def _another_connection_works(moving: set) -> bool:
    routes = _default_routes()
    return bool(routes) and routes[0][1] not in moving and proof.gateway_answers(routes[0][1], routes[0][2])


def _cable_out(plan: dict) -> bool:
    iface = plan["iface"]
    if plan["ssid"] is not None:
        return False
    files.run("ip", "link", "set", "dev", iface, "up")
    deadline = time.monotonic() + min(8.0, proof.SECONDS)  # a link takes seconds to come up
    while files.sysfs(f"sys/class/net/{iface}/carrier") == "0":  # unknown is not "no cable"
        if time.monotonic() > deadline:
            return True
        time.sleep(0.5)
    return False


def _let_go(ifaces) -> None:
    for iface in ifaces:
        files.run("systemctl", "stop", f"ifup@{iface}.service", f"taos-ifup-{iface}.service", timeout=60)
        files.run("ifdown", iface, timeout=60)


def _take_back(ifaces) -> None:
    for iface in ifaces:
        proof.bring_up(iface)


def _take_up(record: dict) -> None:
    files.run("nmcli", "connection", "reload")
    files.run("nmcli", "general", "reload", "conf")
    for port in record["ports"]:
        files.run("nmcli", "device", "set", port["iface"], "managed", "yes")
        files.run("nmcli", "--wait", "30", "connection", "up", port["profile"], timeout=45)


def handover(conf_command, finish_install: bool) -> int:
    if adopt.reconcile() == "stop" and journal.load() is not None:
        proof.verify()  # an earlier takeover that has not been checked yet
    config = adopt.ready(conf_command)
    if config is None:
        return 0
    if files.run("systemctl", "is-active", "--quiet", "NetworkManager.service")[0] != 0:
        files.log("NetworkManager is not running; the network moves at the next start")
        return 0
    plans = adopt.candidates(config, at_start=False)
    for plan in plans:
        own = [m for m, dev, _ in _default_routes() if dev == plan["iface"]]
        plan["metric"] = own[0] if own else None

    empty = [p for p in plans if _cable_out(p)]
    record = adopt.commit(config, empty, conf_command, _let_go, _take_back)
    if record:
        _take_up(record)
        journal.finish(record)  # nothing is on the cable, so there is nothing to prove

    used = [p for p in plans if p not in empty]
    if used and not (finish_install or _another_connection_works({p["iface"] for p in used})):
        files.log("the only connection moves at the next start: " + " ".join(p["iface"] for p in used))
        return 0
    config = adopt.ready(conf_command)
    record = config and adopt.commit(config, used, conf_command, _let_go, _take_back)
    if record:
        _take_up(record)
        proof.judge(record, record["ports"])
    return 0
