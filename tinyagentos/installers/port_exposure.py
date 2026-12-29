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



def _container_rows(ps_json: str) -> list[dict] | None:
    """Rows from ``compose ps -a --format json``; None when unreadable.

    Compose prints one JSON array or one JSON object per line, and run_cmd
    merges stderr in, so non-JSON lines (warnings) are skipped.
    """
    rows: list[dict] = []
    for line in ps_json.splitlines():
        line = line.strip()
        if not line.startswith(("{", "[")):
            continue
        try:
            data = json.loads(line)
        except ValueError:
            return None
        rows.extend(d for d in (data if isinstance(data, list) else [data]) if isinstance(d, dict))
    return rows


# States in which a container holds its ports, or takes them again by itself.
_LIVE = frozenset({"running", "restarting", "paused"})


def _live(rows: list[dict]) -> list[dict]:
    return [r for r in rows if str(r.get("State", "")).lower() in _LIVE]


def _wrong_bind(bind: str, rows: list[dict]) -> bool:
    """True when a live container publishes a port on another address than *bind*."""
    urls = [p.get("URL") for r in _live(rows) for p in (r.get("Publishers") or [])
            if isinstance(p, dict) and p.get("PublishedPort")]
    if bind == LOOPBACK:
        return any(u != LOOPBACK for u in urls)
    return any(u == LOOPBACK for u in urls)


def _between_restarts(rows: list[dict]) -> bool:
    """True when a container is restarting and so shows no address to judge."""
    return any(str(r.get("State", "")).lower() == "restarting" and not r.get("Publishers")
               for r in rows)


async def apply_network_exposure(apps_dir: Path, app_id: str) -> dict:
    """Make a Docker app's published ports match its exposure choice.

    Rewrites the compose file in place (host ports kept, so the runtime
    location and /apps/{id}/ URL do not change), then checks what the LIVE
    containers (running, restarting, paused) actually publish: one still on
    the old address is recreated with ``up -d --pull never`` (no image
    upgrade, volumes kept), even when the file was already rewritten by an
    earlier, failed attempt. Success means the containers were read again
    afterwards and none publishes the old address. A paused app is not
    recreated, which would start it: it is reported as not moved.
    An app with no containers stays as it is and picks the change up on its
    next start; one whose containers exist but are all stopped is reported
    ``pending`` so the caller can check again.
    """
    app_dir = apps_dir / app_id
    compose_path = app_dir / "docker-compose.yaml"
    if not compose_path.exists():
        return {"success": False, "error": "docker-compose.yaml not found"}
    bind = bind_address(app_dir)
    changed = rebind_compose_file(compose_path, bind)
    result = {"changed": changed, "bind": bind, "recreated": False}
    base = ["docker", "compose", "-f", str(compose_path)]

    async def _read() -> tuple[list[dict] | None, str]:
        code, output = await run_cmd(base + ["ps", "-a", "--format", "json"], cwd=str(app_dir))
        return (_container_rows(output) if code == 0 else None), output

    rows, output = await _read()
    if rows is None:
        return {**result, "success": False, "error": f"could not read app state: {output[:200]}"}
    if rows and not _live(rows):
        # Containers exist but none runs yet (Docker still starting them at
        # boot would bring them up on the old address): check again later.
        return {**result, "success": False, "pending": True, "error": "app not running yet"}
    wrong = _wrong_bind(bind, rows)
    if not rows or not (changed or wrong or _between_restarts(rows)):
        return {**result, "success": True}
    moving = [r for r in rows if str(r.get("State", "")).lower() != "paused"]
    if wrong and not _wrong_bind(bind, moving):
        return {**result, "success": False,
                "error": f"app is paused and still published on the old address, not {bind}; "
                         "resume it, then restart taOS"}
    code, output = await run_cmd(base + ["up", "-d", "--pull", "never"], cwd=str(app_dir))
    if code != 0 and "unknown flag" in output:
        code, output = await run_cmd(base + ["up", "-d"], cwd=str(app_dir))
    if code != 0:
        return {**result, "success": False, "error": f"recreate failed: {output[:200]}"}
    rows, output = await _read()
    if rows is None:
        return {**result, "success": False, "recreated": True,
                "error": f"recreated, but could not read app state: {output[:200]}"}
    if _wrong_bind(bind, rows):
        return {**result, "success": False, "recreated": True,
                "error": f"recreated, but a port is still not on {bind}"}
    return {**result, "success": True, "recreated": True}
