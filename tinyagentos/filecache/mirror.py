"""Metadata mirror of the home tree, kept current from the change feed."""
from __future__ import annotations


class MetadataMirror:
    """Mirror of the person's whole tree from the home.

    Holds path -> {size, mtime, hash, version} and is updated from the
    home's change feed (changes since N).
    """

    def __init__(self, home):
        self.home = home
        self.entries: dict[str, dict] = {}
        self.seen_version = 0

    def update(self, since: int | None = None) -> list[dict]:
        """Apply changes from the home since `since` (default: last cursor).

        Returns the applied changes.
        """
        cursor = self.seen_version if since is None else since
        changes = self.home.changes(since=cursor)
        for change in changes:
            self.apply(change)
        if changes:
            self.seen_version = max(change["version"] for change in changes)
        return changes

    def apply(self, change: dict) -> None:
        path = change["path"]
        if change.get("op") == "delete":
            self.entries.pop(path, None)
            return
        self.entries[path] = {
            "size": change["size"],
            "mtime": change["mtime"],
            "hash": change["hash"],
            "version": change["version"],
        }

    def version(self, path: str) -> int | None:
        entry = self.entries.get(path)
        if entry is None:
            return None
        return entry["version"]

    def acknowledged(self, path: str, version: int, hash: str) -> bool:
        """True if the home acknowledges exactly `version` + `hash` for `path`."""
        entry = self.entries.get(path)
        return (
            entry is not None
            and entry["version"] == version
            and entry["hash"] == hash
        )
