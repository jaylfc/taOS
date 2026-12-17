"""Bind-mount handling for ``create_container``.

Extracted from ``tinyagentos/containers/__init__.py`` so the mount normalisation
and the readonly / idmap-shift Incus disk-device wiring live in one place
instead of inline in the (already large) ``create_container``. The module is
import-light on purpose: it takes the runner and the target as arguments and
holds no container state, so ``create_container`` stays the single caller and
the existing ``tinyagentos.containers._run`` patch point keeps working.
"""
from __future__ import annotations

import logging
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)

# A mount is a (host_path, container_path) pair, a (host_path, container_path,
# readonly) triple, or a dict with source/host_path, path/container_path,
# readonly and/or shift keys.
MountSpec = "tuple[str, str] | tuple[str, str, bool] | dict"


def _normalise_mount(mount) -> tuple[str, str, bool, str | None]:
    """Return ``(host_path, container_path, readonly, shift)`` for one mount spec."""
    if isinstance(mount, dict):
        host_path = mount.get("source", mount.get("host_path", ""))
        container_path = mount.get("path", mount.get("container_path", ""))
        readonly = bool(mount.get("readonly", False))
        shift = mount.get("shift")
    elif len(mount) == 3:
        host_path, container_path, readonly = mount
        shift = None
    elif len(mount) == 2:
        host_path, container_path = mount
        readonly = False
        shift = None
    else:
        host_path, container_path = mount
        readonly = False
        shift = None
    return host_path, container_path, readonly, shift


def _disk_device_cmd(
    target: str,
    idx: int,
    host_path: str,
    container_path: str,
    readonly: bool,
    shift,
    host_uid: int | None,
) -> list[str]:
    """Build the ``incus config device add ... disk`` command for one mount."""
    device_name = f"taos-mount-{idx}"
    cmd = [
        "incus", "config", "device", "add", target, device_name, "disk",
        f"source={host_path}", f"path={container_path}",
    ]
    if readonly:
        cmd.append("readonly=true")
    # Honour uid mapping: raw.idmap is set on the container when host_uid
    # is provided; shift=true on the disk device is also accepted by Incus
    # for idmapped mounts and satisfies per-device idmap/shift requirements.
    if shift is True or (shift is None and host_uid is not None):
        cmd.append("shift=true")
    elif isinstance(shift, str) and shift:
        cmd.append(f"shift={shift}")
    return cmd


async def apply_mounts(
    target: str,
    mounts,
    host_uid: int | None,
    run: Callable[..., Awaitable[tuple[int, str]]],
) -> dict | None:
    """Attach every bind mount to ``target`` as an Incus disk device.

    Returns ``None`` when all mounts were applied, or the ``{"success": False,
    "error": ...}`` dict to hand back to the caller when a readonly mount has
    no host path (the install must be refused). ``run`` is the container
    module's ``_run`` so the existing test patch point keeps working.
    """
    for idx, mount in enumerate(mounts or []):
        host_path, container_path, readonly, shift = _normalise_mount(mount)

        if readonly and not host_path:
            return {
                "success": False,
                "error": f"mount {idx}: host path is required for readonly mount",
            }

        cmd = _disk_device_cmd(target, idx, host_path, container_path, readonly, shift, host_uid)
        mcode, mout = await run(cmd)
        if mcode != 0:
            logger.error(f"incus mount {host_path}->{container_path} failed: {mout}")
    return None