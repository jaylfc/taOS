"""Network exposure for local LXC Store service apps (``taos-svc-<id>``).

The app's incus proxy device listens on loopback, where the signed-in
``/apps/{id}/`` proxy reaches it. An owner can open one app to the network;
that choice is stored on the container itself as ``user.taos-lan=true``, so
deleting the container (uninstall) removes it and a reinstall starts closed.

Only host-bound tcp proxy devices are touched; agent containers and devices
that bind inside the instance never are, and a device is changed only after
its current value was read and recognised.
"""
from __future__ import annotations

import json
import logging
import shutil

from tinyagentos import containers
from tinyagentos.installers.port_exposure import ALL_INTERFACES, LOOPBACK

logger = logging.getLogger(__name__)

SVC_PREFIX = "taos-svc-"
LAN_KEY = "user.taos-lan"
_TIMEOUT = 30


async def _rows(names: set[str]) -> list[dict] | None:
    if not names or shutil.which("incus") is None:
        return []
    code, output = await containers._run(
        ["incus", "list", "--all-projects", "-f", "json"], timeout=_TIMEOUT,
    )
    if code != 0:
        logger.warning("port exposure: incus list failed: %s", output[:200])
        return None
    try:
        rows = json.loads(output or "[]")
    except ValueError:
        logger.warning("port exposure: incus list output unreadable")
        return None
    return [r for r in rows if isinstance(r, dict) and r.get("name") in names]


def desired_bind(row: dict) -> str:
    lan = str((row.get("config") or {}).get(LAN_KEY, "")).lower() == "true"
    return ALL_INTERFACES if lan else LOOPBACK


async def _reconcile_row(row: dict) -> list[dict]:
    name, project = str(row["name"]), str(row.get("project") or "default")
    want = desired_bind(row)
    results: list[dict] = []
    for dev_name, dev in (row.get("devices") or {}).items():
        if not isinstance(dev, dict) or dev.get("type") != "proxy" or dev.get("bind") == "instance":
            continue
        listen = str(dev.get("listen") or "")
        head, _, port = listen.rpartition(":")
        proto, _, host = head.partition(":")
        if proto != "tcp" or not port.isdigit() or host == want:
            continue
        new_listen = f"tcp:{want}:{port}"
        code, out = await containers._run(
            ["incus", "config", "device", "set", name, dev_name,
             f"listen={new_listen}", "--project", project],
            timeout=_TIMEOUT,
        )
        ok = code == 0
        (logger.warning if ok else logger.error)(
            "port exposure: %s/%s listen %s -> %s (ok=%s)", name, dev_name, listen, new_listen, ok,
        )
        results.append({"container": name, "device": dev_name, "success": ok,
                        "listen": new_listen if ok else listen,
                        **({} if ok else {"error": out[:200]})})
    return results


async def reconcile_lxc_apps(app_ids: set[str]) -> list[dict]:
    """Bring each local LXC app's proxy devices to its chosen bind."""
    rows = await _rows({f"{SVC_PREFIX}{a}" for a in app_ids})
    if rows is None:
        return [{"success": False, "error": "incus state unknown; LXC apps not checked"}]
    results: list[dict] = []
    for row in rows:
        results.extend(await _reconcile_row(row))
    return results


async def get_lxc_lan(app_id: str) -> dict | None:
    rows = await _rows({f"{SVC_PREFIX}{app_id}"})
    if not rows:
        return None
    want = desired_bind(rows[0])
    return {"lan": want == ALL_INTERFACES, "bind": want}


async def set_lxc_lan(app_id: str, enabled: bool) -> dict:
    rows = await _rows({f"{SVC_PREFIX}{app_id}"})
    if not rows:
        return {"success": False, "error": "LXC container not found"}
    row = rows[0]
    code, out = await containers._run(
        ["incus", "config", "set", str(row["name"]), f"{LAN_KEY}={'true' if enabled else 'false'}",
         "--project", str(row.get("project") or "default")],
        timeout=_TIMEOUT,
    )
    if code != 0:
        return {"success": False, "error": f"could not store the choice: {out[:200]}"}
    row.setdefault("config", {})[LAN_KEY] = "true" if enabled else "false"
    devices = await _reconcile_row(row)
    ok = all(d["success"] for d in devices)
    return {"success": ok, "bind": desired_bind(row), "devices": devices}
