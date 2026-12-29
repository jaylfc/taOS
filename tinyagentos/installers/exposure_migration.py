"""Start-up step: move existing Store service apps onto their chosen bind.

Installs made before loopback became the default published every app port
on all interfaces. On each controller start this step brings every
installed app in line with its exposure choice (loopback unless the owner
opened it to the network, see ``port_exposure``):

* Docker apps: the compose file is rewritten in place with the SAME host
  ports, so runtime locations and ``/apps/{id}/`` URLs are unchanged. A
  running app is recreated (``docker compose up -d``, volumes kept, a few
  seconds of downtime); a stopped app stays stopped.
* Local LXC apps (installed apps recorded as ``backend=lxc`` on loopback,
  container ``taos-svc-<id>``): a proxy device listening on
  ``tcp:0.0.0.0:<port>`` is set to ``tcp:127.0.0.1:<port>``. Agent
  containers are never touched, and only a host-bound device whose current
  value was read and recognised is changed.

The step is idempotent: once everything matches, it changes nothing. Every
change and every failure is logged per app; one app failing never stops
the others.
"""
from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

from tinyagentos import containers
from tinyagentos.installers.port_exposure import (
    ALL_INTERFACES,
    LOOPBACK,
    valid_app_id,
)

logger = logging.getLogger(__name__)

_SVC_PREFIX = "taos-svc-"
_INCUS_TIMEOUT = 30


def resolve_apps_dir(state) -> Path | None:
    """The apps dir the Store install route uses (state.apps_dir, else data_dir/apps)."""
    apps_dir = getattr(state, "apps_dir", None)
    if apps_dir is None:
        data_dir = getattr(state, "data_dir", None)
        if data_dir is None:
            return None
        apps_dir = Path(data_dir) / "apps"
    return Path(apps_dir)


async def narrow_docker_apps(apps_dir: Path) -> list[dict]:
    from tinyagentos.installers.docker_installer import DockerInstaller

    results: list[dict] = []
    if not apps_dir.is_dir() or shutil.which("docker") is None:
        return results
    installer = DockerInstaller(apps_dir=apps_dir)
    for app_dir in sorted(p for p in apps_dir.iterdir() if p.is_dir()):
        app_id = app_dir.name
        if not valid_app_id(app_id) or not installer._compose_path(app_id).exists():
            continue
        try:
            res = await installer.apply_network_exposure(app_id)
        except Exception as exc:  # noqa: BLE001 - one app must not stop the rest
            logger.error("port exposure: %s failed: %s", app_id, exc)
            results.append({"app_id": app_id, "success": False, "error": str(exc)})
            continue
        if res.get("changed"):
            logger.warning(
                "port exposure: %s now listens on %s (recreated=%s, ok=%s)",
                app_id, res.get("bind"), res.get("recreated"), res.get("success"),
            )
        elif not res.get("success"):
            logger.error("port exposure: %s: %s", app_id, res.get("error"))
        results.append({"app_id": app_id, **res})
    return results


async def local_lxc_app_ids(state) -> set[str]:
    """Installed apps recorded as local LXC services (runtime host loopback)."""
    store = getattr(state, "installed_apps", None)
    ids: set[str] = set()
    if store is None:
        return ids
    for row in await store.list_installed():
        app_id = row.get("app_id") if isinstance(row, dict) else None
        if not app_id:
            continue
        loc = await store.get_runtime_location(app_id)
        if loc and loc.get("backend") == "lxc" and loc.get("runtime_host") in (LOOPBACK, "localhost"):
            ids.add(app_id)
    return ids


async def narrow_local_lxc_apps(app_ids: set[str]) -> list[dict]:
    results: list[dict] = []
    if not app_ids or shutil.which("incus") is None:
        return results
    wanted = {f"{_SVC_PREFIX}{a}" for a in app_ids}
    code, output = await containers._run(
        ["incus", "list", "--all-projects", "-f", "json"], timeout=_INCUS_TIMEOUT,
    )
    if code != 0:
        logger.warning("port exposure: incus list failed; LXC apps not checked: %s", output[:200])
        return results
    try:
        rows = json.loads(output or "[]")
    except ValueError:
        logger.warning("port exposure: incus list output unreadable; LXC apps not checked")
        return results
    wide = f"tcp:{ALL_INTERFACES}:"
    for row in rows:
        name = str(row.get("name") or "")
        if name not in wanted:
            continue
        project = str(row.get("project") or "default")
        for dev_name, dev in (row.get("devices") or {}).items():
            if not isinstance(dev, dict) or dev.get("type") != "proxy":
                continue
            listen = str(dev.get("listen") or "")
            if not listen.startswith(wide) or dev.get("bind") == "instance":
                continue
            new_listen = f"tcp:{LOOPBACK}:{listen[len(wide):]}"
            code, out = await containers._run(
                ["incus", "config", "device", "set", name, dev_name,
                 f"listen={new_listen}", "--project", project],
                timeout=_INCUS_TIMEOUT,
            )
            ok = code == 0
            log = logger.warning if ok else logger.error
            log("port exposure: %s/%s listen %s -> %s (ok=%s)", name, dev_name, listen, new_listen, ok)
            results.append({"container": name, "device": dev_name, "success": ok,
                            "listen": new_listen if ok else listen,
                            **({} if ok else {"error": out[:200]})})
    return results


async def run_port_exposure_migration(state) -> dict:
    report: dict = {"docker": [], "lxc": []}
    apps_dir = resolve_apps_dir(state)
    if apps_dir is not None:
        report["docker"] = await narrow_docker_apps(apps_dir)
    try:
        lxc_ids = await local_lxc_app_ids(state)
    except Exception as exc:  # noqa: BLE001 - report, do not guess
        logger.error("port exposure: installed-apps lookup failed; LXC apps not checked: %s", exc)
        lxc_ids = set()
    report["lxc"] = await narrow_local_lxc_apps(lxc_ids)
    return report
