"""Read-only inventory of this machine's drives, as storage areas.

Runs ``lsblk --json`` (argument list, no shell), reads ``/proc/self/mountinfo``
and ``os.statvfs`` for mounted areas.  It never opens a device and never
writes.  Unknown values are ``None``, never zero.
"""
from __future__ import annotations

import json
import os
import subprocess
from typing import Callable

LSBLK_COLUMNS = (
    "NAME,PATH,SIZE,FSTYPE,LABEL,UUID,PARTUUID,MODEL,SERIAL,TRAN,ROTA,RM,RO,MOUNTPOINTS,TYPE"
)
LSBLK_ARGV = ["lsblk", "--json", "-b", "-o", LSBLK_COLUMNS]

# Containers and members that are not a usable filesystem on their own.
_NOT_A_FILESYSTEM = frozenset({
    "crypto_LUKS", "LVM2_member", "linux_raid_member", "zfs_member",
    "bcache", "isw_raid_member", "ddf_raid_member",
})
_SKIP_TYPES = frozenset({"loop", "rom", "zram"})
_SYSTEM_MOUNTS = ("/", "/boot", "/boot/efi", "/efi", "[SWAP]")


class InventoryError(RuntimeError):
    """lsblk could not be run or its output could not be read."""


def _run_lsblk(argv: list[str]) -> str:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise InventoryError(f"lsblk failed to run: {exc}") from exc
    if done.returncode != 0:
        raise InventoryError(f"lsblk exited {done.returncode}: {done.stderr.strip()[:200]}")
    return done.stdout


def _read_mountinfo() -> str:
    try:
        with open("/proc/self/mountinfo", encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        raise InventoryError(f"cannot read mountinfo: {exc}") from exc


def _statvfs(mount_point: str):
    return os.statvfs(mount_point)


def _unescape(field: str) -> str:
    """mountinfo octal-escapes space, tab, newline and backslash (\\040 ...)."""
    out, i = [], 0
    while i < len(field):
        if field[i] == "\\" and field[i + 1:i + 4].isdigit():
            out.append(chr(int(field[i + 1:i + 4], 8)))
            i += 4
        else:
            out.append(field[i])
            i += 1
    return "".join(out)


def parse_mountinfo(text: str) -> dict[str, list[dict]]:
    """Map a mount source (device path) to its mounts."""
    by_source: dict[str, list[dict]] = {}
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        if not sep:
            continue
        pre, post = left.split(), right.split()
        if len(pre) < 6 or len(post) < 2:
            continue
        opts = set(pre[5].split(",")) | set(post[2].split(",") if len(post) > 2 else [])
        by_source.setdefault(post[1], []).append({
            "mount_point": _unescape(pre[4]), "root": pre[3], "fstype": post[0],
            "read_only": "ro" in opts,
        })
    return by_source


def _mount_points(node: dict) -> list[str]:
    raw = node.get("mountpoints")
    if raw is None:
        raw = [node.get("mountpoint")]
    return [m for m in raw if m]


def _walk(node: dict, disk: dict, inherited: dict, out: list[dict]) -> None:
    ctx = dict(inherited)
    for key in ("model", "serial", "tran", "rota", "rm"):
        if node.get(key) is not None:
            ctx[key] = node[key]
    if node.get("type") == "crypt":
        ctx["encrypted"] = True
    ro_dev = bool(node.get("ro"))
    row = {"node": node, "disk": disk, "ctx": ctx, "ro_dev": ro_dev}
    out.append(row)
    for child in node.get("children") or []:
        _walk(child, disk, ctx, out)


def _is_filesystem(node: dict) -> bool:
    fs = node.get("fstype")
    return bool(fs) and fs not in _NOT_A_FILESYSTEM


def collect(run_lsblk: Callable | None = None, read_mountinfo: Callable | None = None,
            statvfs: Callable | None = None) -> list[dict]:
    """Return one dict per filesystem on this machine (see module docstring)."""
    run_lsblk = run_lsblk or _run_lsblk
    read_mountinfo = read_mountinfo or _read_mountinfo
    statvfs = statvfs or _statvfs
    try:
        tree = json.loads(run_lsblk(list(LSBLK_ARGV)))
    except json.JSONDecodeError as exc:
        raise InventoryError(f"lsblk output is not JSON: {exc}") from exc
    mounts = parse_mountinfo(read_mountinfo())

    rows: list[dict] = []
    for disk in tree.get("blockdevices") or []:
        if disk.get("type") in _SKIP_TYPES:
            continue
        _walk(disk, disk, {}, rows)

    # A physical disk is "the system disk" when any filesystem on it holds a system mount.
    system_disks: dict[str, str] = {}
    for row in rows:
        node = row["node"]
        live = {m["mount_point"] for m in mounts.get(node.get("path"), [])}
        held = [m for m in set(_mount_points(node)) | live if m in _SYSTEM_MOUNTS]
        if node.get("fstype") == "swap":
            held.append("[SWAP]")
        if held:
            system_disks.setdefault(row["disk"]["name"], held[0])

    areas = []
    for row in rows:
        node, ctx = row["node"], row["ctx"]
        if not _is_filesystem(node):
            continue
        areas.append(_area(row, ctx, mounts, system_disks, statvfs))
    return areas


def _area(row: dict, ctx: dict, mounts: dict, system_disks: dict, statvfs: Callable) -> dict:
    node = row["node"]
    live = mounts.get(node.get("path"), [])
    fstype = node.get("fstype")
    if live:
        mounted_fs = live[0]["fstype"]
        fstype = fstype if mounted_fs.startswith("fuse") else mounted_fs
    points = [m["mount_point"] for m in live] or _mount_points(node)
    real = [p for p in points if p.startswith("/")]
    # One record decides both where the area is and whether it is read-only.
    shown = next((m for m in live if m["root"] == "/"), live[0] if live else None)
    mount_point = shown["mount_point"] if shown else (real[0] if real else None)
    read_only = row["ro_dev"] or bool(shown and shown["read_only"])
    uuid, partuuid, serial = node.get("uuid"), node.get("partuuid"), ctx.get("serial")
    # The partition's own UUID (PARTUUID) is the stable identity; a serial alone is not
    # (two partitions on one disk share it, and a kernel name in the id changes after a
    # reboot), so a serial-only drive is listed but never adoptable. Never a kernel name
    # in a stable id: with no UUID and no PARTUUID the drive is refused for adoption.
    stable = bool(uuid or partuuid)
    area_id = uuid or partuuid or (f"serial:{serial}" if serial else f"dev:{node['name']}")

    size = used = free = None
    usage_error = None
    if mount_point:
        try:
            st = statvfs(mount_point)
            total = st.f_frsize * st.f_blocks
            free = st.f_frsize * st.f_bavail
            used = total - st.f_frsize * st.f_bfree
        except OSError as exc:
            usage_error = f"{mount_point}: {exc}"
    size = node.get("size")
    system_hold = system_disks.get(row["disk"]["name"])
    return {
        "id": area_id, "stable_id": stable, "name": node["name"], "path": node.get("path"),
        "uuid": uuid, "label": node.get("label"), "model": ctx.get("model"),
        "serial": serial, "transport": ctx.get("tran"), "size_bytes": size,
        "used_bytes": used, "free_bytes": free, "usage_error": usage_error,
        "fstype": fstype, "encrypted": bool(ctx.get("encrypted")),
        "mount_point": mount_point, "read_only": bool(read_only),
        "is_system": system_hold is not None,
        "system_reason": f"shares a disk with {system_hold}" if system_hold else None,
        "removable": bool(ctx.get("rm")), "rotational": ctx.get("rota"),
    }
