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


def normalise_mount(mount: MountSpec) -> tuple[str, str, bool, str | None]:
    """Return ``(host_path, container_path, readonly, shift)`` for one mount spec.

    Accepted forms:
    - (host_path, container_path) -> readonly=False, shift=None
    - (host_path, container_path, readonly) -> shift=None
    - {"source": ..., "path": ..., "readonly": ..., "shift": ...}
      Also accepts "host_path" for "source" and "container_path" for "path".

    Raises ValueError if the mount spec is invalid.
    """
    if isinstance(mount, dict):
        host_path = mount.get("source", mount.get("host_path", ""))
        container_path = mount.get("path", mount.get("container_path", ""))
        readonly = bool(mount.get("readonly", False))
        shift = mount.get("shift")
    elif isinstance(mount, tuple):
        if len(mount) == 3:
            host_path, container_path, readonly = mount
            shift = None
        elif len(mount) == 2:
            host_path, container_path = mount
            readonly = False
            shift = None
        else:
            raise ValueError(f"mount tuple must have 2 or 3 elements, got {len(mount)}")
    else:
        raise ValueError(f"mount must be tuple or dict, got {type(mount).__name__}")

    # Validate host and container paths: refuse empty, not absolute, .., newline/NUL/colon/space/%
    for path_name, path in [("host_path", host_path), ("container_path", container_path)]:
        if not path:
            raise ValueError(f"{path_name} path is empty")
        if not path.startswith("/"):
            raise ValueError(f"{path_name} path is not absolute: {path!r}")
        if ".." in path.split("/"):
            raise ValueError(f"{path_name} path contains '..' component: {path!r}")
        if "\n" in path or "\r" in path:
            raise ValueError(f"{path_name} path contains newline or carriage return: {path!r}")
        if "\x00" in path:
            raise ValueError(f"{path_name} path contains NUL: {path!r}")
        if ":" in path:
            raise ValueError(f"{path_name} path contains colon (splitter for docker, apple, systemd): {path!r}")
        if " " in path:
            raise ValueError(f"{path_name} path contains space: {path!r}")
        if "%" in path:
            raise ValueError(f"{path_name} path contains %: {path!r}")

    return host_path, container_path, readonly, shift


def refuse_mount_spec(mount: MountSpec) -> str | None:
    """Return an error string if *mount* is invalid, or ``None`` when it is fine.

    This is the "normalise-and-refuse" half of the old ``apply_mounts``: it
    validates the mount spec and rejects ones that cannot be applied (e.g. a
    readonly mount with no host path).  Call this *before* launching the
    container so that a failed check never leaves a running container behind.
    """
    try:
        host_path, container_path, readonly, _ = normalise_mount(mount)
    except ValueError as e:
        return f"mount spec error: {e}"

    if readonly and not host_path:
        return f"host path is required for readonly mount"

    return None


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
    # Only add shift when the mount spec itself asks for it (shift is True).
    # Do NOT add shift just because host_uid is set — the container already has
    # raw.idmap set separately in create_container, and adding shift=true here
    # would create a second id mapping.
    if shift is True:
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
    "error": ...}`` dict to hand back to the caller when a mount failed to
    attach. ``run`` is the container module's ``_run`` so the existing test
    patch point keeps working.

    This is the "attach" half of the old ``apply_mounts``: it runs after the
    container has been launched.  If any attachment fails, the caller is
    responsible for deleting the container (the caller in
    ``create_container`` will do that).
    """
    for idx, mount in enumerate(mounts or []):
        try:
            host_path, container_path, readonly, shift = normalise_mount(mount)
        except ValueError as e:
            return {"success": False, "error": f"mount {idx}: {e}"}

        if readonly and not host_path:
            return {
                "success": False,
                "error": f"mount {idx}: host path is required for readonly mount",
            }

        cmd = _disk_device_cmd(target, idx, host_path, container_path, readonly, shift, host_uid)
        mcode, mout = await run(cmd)
        if mcode != 0:
            logger.error(f"incus mount {host_path}->{container_path} failed: {mout}")
            return {"success": False, "error": f"mount {idx}: failed to attach: {mout}"}
    return None


def resolve_manifest_mounts(
    manifest_mounts: list[dict] | None,
    host_mounts: dict[str, str] | None,
) -> list[tuple[str, str, bool]] | str:
    """Turn the manifest's ``mounts`` and ``host_mounts`` into (host, container, readonly).

    Each manifest mount is {name, path, readonly?}; host paths come from
    host_mounts[name]. Returns the list of ``(host_path, container_path,
    readonly)`` tuples, or an error text string when a mount is invalid.
    """
    resolved: list[tuple[str, str, bool]] = []
    for idx, m in enumerate(manifest_mounts or []):
        name = m.get("name")
        container_path = m.get("path")
        readonly = bool(m.get("readonly", False))
        if not name:
            return f"mount {idx}: missing 'name'"
        if not container_path:
            return f"mount {idx}: missing 'path'"
        if host_mounts is None or name not in host_mounts:
            return f"mount {idx}: no host path for mount '{name}' (provide host_mounts)"
        host_path = host_mounts[name]
        if not host_path:
            return f"mount {idx}: empty host path for mount '{name}'"
        resolved.append((host_path, container_path, readonly))
    return resolved
