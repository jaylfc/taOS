"""Which content kinds a filesystem may hold (design: cluster-storage-areas.md).

``refusal`` answers one question, "may this kind live on this filesystem?",
and returns the one-line reason when it may not.  Phase 1 additionally gates
the kinds that need the later phases (live databases, incus volumes, files).
"""
from __future__ import annotations

# Content kinds taOS will eventually place; only PHASE1_KINDS are adoptable now.
ALL_KINDS = (
    "models", "model-archive", "agents", "images", "controller",
    "memory", "backups", "files", "media", "scratch",
)
PHASE1_KINDS = ("models", "model-archive", "backups", "media")

# Kinds that need real POSIX semantics (ownership, modes, symlinks, locking).
_POSIX_ONLY = frozenset({"agents", "images", "controller", "memory", "files", "scratch"})

_POSIX_FS = frozenset({"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "zfs"})
_PLAIN_FS = frozenset({"ntfs", "ntfs3", "exfat"})
_FAT_FS = frozenset({"vfat", "fat", "fat32"})

_POSIX_REASON = "needs POSIX ownership, modes, symlinks and local locking, which {fs} cannot give"
_FAT_REASON = "FAT32 cannot hold files over 4 GB, so it cannot hold {kind}"
_FAT_BIG = frozenset({"models", "model-archive"})


def fs_class(fstype: str | None) -> str | None:
    """'posix', 'plain' (ntfs/exfat), 'fat', or None for an unsupported filesystem."""
    fs = (fstype or "").lower()
    if fs in _POSIX_FS:
        return "posix"
    if fs in _PLAIN_FS:
        return "plain"
    if fs in _FAT_FS:
        return "fat"
    return None


def refusal(fstype: str | None, kind: str) -> str | None:
    """Reason ``kind`` may not live on ``fstype`` in this phase, else None."""
    if kind not in ALL_KINDS:
        return f"unknown content kind {kind!r}"
    cls = fs_class(fstype)
    if cls is None:
        return f"filesystem {fstype or 'unknown'!r} is not supported for adoption"
    if cls != "posix" and kind in _POSIX_ONLY:
        return _POSIX_REASON.format(fs=fstype)
    if cls == "fat" and kind in _FAT_BIG:
        return _FAT_REASON.format(kind=kind)
    if kind not in PHASE1_KINDS:
        return f"{kind} placement is not available in this phase"
    return None


def validate_content(fstype: str | None, content: list[str]) -> list[str]:
    """Return the normalised (sorted, de-duplicated) kinds, or raise ValueError
    naming every refused kind with its reason."""
    kinds = sorted({str(k).strip() for k in content or [] if str(k).strip()})
    if not kinds:
        raise ValueError("choose at least one thing this area is for")
    problems = [f"{k}: {why}" for k in kinds if (why := refusal(fstype, k))]
    if problems:
        raise ValueError("; ".join(problems))
    return kinds
