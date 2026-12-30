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
  container ``taos-svc-<id>``): see ``lxc_exposure``. Retried the same way
  when Incus does not answer yet.

Idempotent; every change and every failure is logged per app; one app
failing never stops the others. What still fails after the last retry is
also a notification to the administrator, because the port stays open.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

from tinyagentos.installers.lxc_exposure import reconcile_lxc_apps
from tinyagentos.installers.packaged import legacy_apps_dir
from tinyagentos.installers.port_exposure import (
    LOOPBACK,
    apply_network_exposure,
    valid_app_id,
)

logger = logging.getLogger(__name__)

# Docker and Incus may come up after the controller: retry apps whose state
# could not be read, then leave it to the next start.
DOCKER_RETRY_DELAYS = (30, 60, 120, 300)

NOTICE_REF = "app-port-exposure"


def resolve_apps_dir(state) -> Path | None:
    """The apps dir the Store install route uses (state.apps_dir, else data_dir/apps)."""
    apps_dir = getattr(state, "apps_dir", None)
    if apps_dir is None:
        data_dir = getattr(state, "data_dir", None)
        if data_dir is None:
            return None
        apps_dir = Path(data_dir) / "apps"
    return Path(apps_dir)


def docker_app_dir(state, app_id: str) -> Path | None:
    """The folder that holds *app_id*: the current apps dir, else the one of
    v1 installs, which the documented update never moved."""
    for apps_dir in (resolve_apps_dir(state), legacy_apps_dir()):
        if apps_dir is not None and (apps_dir / app_id / "docker-compose.yaml").is_file():
            return apps_dir / app_id
    return None


async def narrow_all_docker_apps(state, only: set[str] | None = None) -> list[dict]:
    """Both apps folders. An app that is in both is one Docker project (named
    after its folder), so only the current copy is applied."""
    current, legacy = resolve_apps_dir(state), legacy_apps_dir()
    results = [] if current is None else await narrow_docker_apps(current, only)
    if current is None or current.resolve() != legacy.resolve():
        old = {p.name for p in legacy.iterdir()} if legacy.is_dir() else set()
        old = {a for a in old if docker_app_dir(state, a) == legacy / a and (only is None or a in only)}
        results += await narrow_docker_apps(legacy, old) if old else []
    return results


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
        if res.get("success") and (res.get("changed") or res.get("recreated")):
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


async def narrow_lxc_apps(state) -> list[dict]:
    try:
        app_ids = await local_lxc_app_ids(state)
    except Exception as exc:  # noqa: BLE001 - report, do not guess
        logger.error("port exposure: installed-apps lookup failed; LXC apps not checked: %s", exc)
        return [{"success": False, "error": f"installed apps could not be read: {exc}"}]
    try:
        return await reconcile_lxc_apps(app_ids)
    except Exception as exc:  # noqa: BLE001 - must not stop the Docker apps
        logger.error("port exposure: LXC apps not checked: %s", exc)
        return [{"success": False, "error": str(exc)}]


async def _notify_admin(state, report: dict) -> None:
    """Tell the owner which apps may still be open; clear an earlier notice."""
    notifications = getattr(state, "notifications", None)
    if notifications is None:
        return
    # A stopped app ("pending") listens nowhere and has its new address on file.
    failed = [r for r in report["docker"] + report["lxc"]
              if not r.get("success") and not r.get("pending")]
    await notifications.archive_by_source_ref("apps", NOTICE_REF)
    if not failed:
        return
    try:
        primary = state.auth.get_primary_user()
        owner = primary["id"] if primary else None
    except Exception:  # noqa: BLE001 - a notice without an owner still arrives
        owner = None
    lines = [
        f"{r.get('app_id') or str(r.get('container', 'LXC apps')).removeprefix('taos-svc-')}: "
        f"{r.get('error') or 'unknown error'}"
        for r in failed
    ]
    await notifications.add(
        title="Some apps may still be open to the network",
        message="taOS could not limit these apps to this machine, so others on your network may "
                "reach them without signing in: " + "; ".join(lines) + ". taOS tries again at its next start.",
        level="warning", source="apps", user_id=owner, data={"request_id": NOTICE_REF},
    )


async def run_port_exposure_migration(state) -> dict:
    report: dict = {"docker": [], "lxc": await narrow_lxc_apps(state)}
    report["docker"] = await narrow_all_docker_apps(state)
    for delay in DOCKER_RETRY_DELAYS:
        docker = {r["app_id"] for r in report["docker"] if not r.get("success")}
        lxc = any(not r.get("success") for r in report["lxc"])
        if not docker and not lxc:
            break
        logger.warning("port exposure: retrying %s in %ss",
                       sorted(docker) + (["LXC apps"] if lxc else []), delay)
        await asyncio.sleep(delay)
        if docker:
            retried = await narrow_all_docker_apps(state, only=docker)
            report["docker"] = [r for r in report["docker"] if r["app_id"] not in docker] + retried
        if lxc:
            report["lxc"] = [r for r in report["lxc"] if r.get("success")] + await narrow_lxc_apps(state)
    await _notify_admin(state, report)
    return report
