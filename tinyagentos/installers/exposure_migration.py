"""Start-up step: move existing Store service apps onto their chosen bind.

Installs made before loopback became the default published every app port
on all interfaces. On each controller start this step brings every
installed app in line with its exposure choice (loopback unless the owner
opened it to the network):

* Docker apps (``port_exposure.apply_network_exposure``): the compose file
  is rewritten in place with the SAME host ports, so runtime locations and
  ``/apps/{id}/`` URLs are unchanged. A running container that still
  publishes the old address is recreated (``up -d --pull never``, volumes
  kept, a few seconds of downtime); a stopped app stays stopped. An app
  whose state could not be read (Docker not up yet) is retried with
  backoff, and every later start checks the live containers again.
* Local LXC apps (installed apps recorded as ``backend=lxc`` on loopback,
  container ``taos-svc-<id>``): see ``lxc_exposure``.

Idempotent; every change and every failure is logged per app; one app
failing never stops the others.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

from tinyagentos.installers.lxc_exposure import reconcile_lxc_apps
from tinyagentos.installers.port_exposure import (
    LOOPBACK,
    apply_network_exposure,
    valid_app_id,
)

logger = logging.getLogger(__name__)

# Docker may come up after the controller: retry apps whose state could
# not be read, then leave it to the next start.
DOCKER_RETRY_DELAYS = (30, 60, 120, 300)


def resolve_apps_dir(state) -> Path | None:
    """The apps dir the Store install route uses (state.apps_dir, else data_dir/apps)."""
    apps_dir = getattr(state, "apps_dir", None)
    if apps_dir is None:
        data_dir = getattr(state, "data_dir", None)
        if data_dir is None:
            return None
        apps_dir = Path(data_dir) / "apps"
    return Path(apps_dir)


async def narrow_docker_apps(apps_dir: Path, only: set[str] | None = None) -> list[dict]:
    results: list[dict] = []
    if not apps_dir.is_dir() or shutil.which("docker") is None:
        return results
    for app_dir in sorted(p for p in apps_dir.iterdir() if p.is_dir()):
        app_id = app_dir.name
        if only is not None and app_id not in only:
            continue
        if not valid_app_id(app_id) or not (app_dir / "docker-compose.yaml").exists():
            continue
        try:
            res = await apply_network_exposure(apps_dir, app_id)
        except Exception as exc:  # noqa: BLE001 - one app must not stop the rest
            logger.error("port exposure: %s failed: %s", app_id, exc)
            results.append({"app_id": app_id, "success": False, "error": str(exc)})
            continue
        if res.get("changed"):
            logger.warning(
                "port exposure: %s now listens on %s (recreated=%s, ok=%s)",
                app_id, res.get("bind"), res.get("recreated"), res.get("success"),
            )
        elif res.get("pending"):
            logger.info("port exposure: %s not running; checked again later", app_id)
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


async def run_port_exposure_migration(state) -> dict:
    report: dict = {"docker": [], "lxc": []}
    try:
        lxc_ids = await local_lxc_app_ids(state)
    except Exception as exc:  # noqa: BLE001 - report, do not guess
        logger.error("port exposure: installed-apps lookup failed; LXC apps not checked: %s", exc)
        lxc_ids = set()
    report["lxc"] = await reconcile_lxc_apps(lxc_ids)
    apps_dir = resolve_apps_dir(state)
    if apps_dir is None:
        return report
    report["docker"] = await narrow_docker_apps(apps_dir)
    for delay in DOCKER_RETRY_DELAYS:
        failed = {r["app_id"] for r in report["docker"] if not r.get("success")}
        if not failed:
            break
        logger.warning("port exposure: retrying %s in %ss", sorted(failed), delay)
        await asyncio.sleep(delay)
        retried = await narrow_docker_apps(apps_dir, only=failed)
        report["docker"] = [r for r in report["docker"] if r["app_id"] not in failed] + retried
    return report
