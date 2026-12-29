"""Which network interface a Store service app's host port listens on.

Store service apps are opened through the controller's signed-in proxy at
``/apps/{id}/``, which reaches each app on ``127.0.0.1:<host_port>``. So by
default every published host port binds the loopback interface only, and
the raw port is not reachable from the LAN or the tailnet.

An owner can open one app to the network on purpose (for example a media
server that TVs on the LAN talk to directly). That choice is stored per app
as ``<apps_dir>/<app_id>/.taos-network.json`` and is written only by the
admin route in ``tinyagentos.routes.app_network``; it is never read from a
manifest or an install request. Uninstalling the app removes its directory
and therefore the choice.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

import yaml

from tinyagentos.installers.base import run_cmd

LOOPBACK = "127.0.0.1"
ALL_INTERFACES = "0.0.0.0"
EXPOSURE_FILE = ".taos-network.json"

_APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
# "host:container" or "ip:host:container", with an optional "/proto" suffix.
_SHORT_PORT_RE = re.compile(
    r"^(?:(?P<ip>\[[^\]]+\]|[^:\[\]]+):)?(?P<host>\d+):(?P<rest>\d+(?:/\w+)?)$"
)


def valid_app_id(app_id: str) -> bool:
    return bool(_APP_ID_RE.match(app_id or "")) and ".." not in app_id


def lan_exposed(app_dir: Path) -> bool:
    """True only when the owner has opened this app to the network."""
    try:
        data = json.loads((app_dir / EXPOSURE_FILE).read_text())
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("lan") is True


def bind_address(app_dir: Path) -> str:
    return ALL_INTERFACES if lan_exposed(app_dir) else LOOPBACK


def _atomic_write(path: Path, text: str, mode: int) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    dir_fd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def set_lan_exposed(app_dir: Path, enabled: bool) -> None:
    _atomic_write(app_dir / EXPOSURE_FILE, json.dumps({"lan": bool(enabled)}) + "\n", 0o600)


def publish_entry(host_port: int, container_port: int, bind: str) -> str:
    return f"{bind}:{host_port}:{container_port}"


def _rebind_entry(entry, bind: str):
    """Return *entry* with its host side bound to *bind*; the port is kept."""
    if isinstance(entry, dict):
        if "published" not in entry:
            return entry
        out = dict(entry)
        out["host_ip"] = bind
        return out
    m = _SHORT_PORT_RE.match(str(entry))
    if not m:
        # A bare container port ("8080") has no fixed host port to keep;
        # taOS never writes that form, so leave it unchanged.
        return entry
    if bind == ALL_INTERFACES and m.group("ip") is None:
        return entry  # no bind address already means every interface
    return f"{bind}:{m.group('host')}:{m.group('rest')}"


def rebind_compose(compose: dict, bind: str) -> bool:
    """Rebind every published port in *compose* in place. True if changed."""
    changed = False
    for service in (compose.get("services") or {}).values():
        if not isinstance(service, dict) or not service.get("ports"):
            continue
        new_ports = [_rebind_entry(p, bind) for p in service["ports"]]
        if new_ports != service["ports"]:
            service["ports"] = new_ports
            changed = True
    return changed


def rebind_compose_file(compose_path: Path, bind: str) -> bool:
    """Rewrite *compose_path* so its published ports bind *bind*.

    Host ports are kept exactly, so the app's recorded runtime location and
    its ``/apps/{id}/`` URL do not change. The file keeps mode 0600 (it can
    carry substituted secrets). Returns True when the file changed.
    """
    compose = yaml.safe_load(compose_path.read_text()) or {}
    if not rebind_compose(compose, bind):
        return False
    _atomic_write(compose_path, yaml.dump(compose, default_flow_style=False), 0o600)
    return True



async def apply_network_exposure(apps_dir: Path, app_id: str) -> dict:
    """Make a Docker app's published ports match its exposure choice.

    Rewrites the existing compose file in place (host ports kept, so the
    runtime location and /apps/{id}/ URL do not change). A running app is
    recreated with ``up -d`` so the new bind takes effect; a stopped app is
    left stopped and picks the change up on its next start.
    """
    app_dir = apps_dir / app_id
    compose_path = app_dir / "docker-compose.yaml"
    if not compose_path.exists():
        return {"success": False, "error": "docker-compose.yaml not found"}
    bind = bind_address(app_dir)
    if not rebind_compose_file(compose_path, bind):
        return {"success": True, "changed": False, "bind": bind, "recreated": False}
    base = ["docker", "compose", "-f", str(compose_path)]
    code, output = await run_cmd(base + ["ps", "-q", "--status", "running"], cwd=str(app_dir))
    if code != 0:
        return {"success": False, "changed": True, "bind": bind,
                "error": f"could not read app state: {output[:200]}"}
    if not output.strip():
        return {"success": True, "changed": True, "bind": bind, "recreated": False}
    code, output = await run_cmd(base + ["up", "-d"], cwd=str(app_dir))
    if code != 0:
        return {"success": False, "changed": True, "bind": bind,
                "error": f"recreate failed: {output[:200]}"}
    return {"success": True, "changed": True, "bind": bind, "recreated": True}
