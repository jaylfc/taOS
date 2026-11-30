"""File cache engine: metadata mirror, content cache, pins, eviction, offline journal."""
from __future__ import annotations

from .cache import CACHED, PINNED, PLACEHOLDER, ContentCache
from .journal import EditJournal
from .mirror import MetadataMirror


class FileCache:
    """File cache engine core.

    Mirrors the home tree metadata from the change feed, keeps a local
    content cache with placeholder, cached, pinned and locally-modified
    states, evicts least recently used acknowledged content when free space
    drops below 15 percent, and queues offline edits for later upload.
    """

    def __init__(self, home, cache_dir, device_id="device", free_space=None, total_space=None):
        self.home = home
        self.device_id = device_id
        self.mirror = MetadataMirror(home)
        self.cache = ContentCache(cache_dir, free_space=free_space, total_space=total_space)
        self.journal = EditJournal(device_id)
        self.pinned_folders: set[str] = set()

    def refresh_from_home(self):
        """Apply the change feed: refresh pinned files, demote stale cached ones."""
        changes = self.mirror.update()
        for change in changes:
            path = change["path"]
            if change.get("op") == "delete":
                self.cache.set_placeholder(path, 0, 0.0, "", change["version"])
                continue
            entry = self.cache.get(path)
            if entry is None:
                if self._under_pinned_folder(path):
                    self._fetch(path, change)
                continue
            if entry.state == PINNED:
                self._fetch(path, change)
            elif entry.state == CACHED:
                if change["version"] != entry.version or change["hash"] != entry.hash:
                    self.cache.set_placeholder(
                        path,
                        change["size"],
                        change["mtime"],
                        change["hash"],
                        change["version"],
                    )
            elif entry.state == PLACEHOLDER:
                self.cache.set_placeholder(
                    path,
                    change["size"],
                    change["mtime"],
                    change["hash"],
                    change["version"],
                )
        if self.cache.needs_eviction():
            self.cache.evict(acknowledged=self.mirror.acknowledged)

    def _under_pinned_folder(self, path):
        for folder in self.pinned_folders:
            if path == folder or path.startswith(folder + "/"):
                return True
        return False

    def _fetch(self, path, change):
        try:
            data = self.home.read(path)
        except FileNotFoundError:
            return
        self.cache.set_pinned(
            path,
            data,
            change["size"],
            change["mtime"],
            change["hash"],
            change["version"],
        )

    def pin(self, path):
        self.cache.pin(path)

    def pin_folder(self, path):
        self.cache.pin_folder(path)
        self.pinned_folders.add(path.rstrip("/"))

    def unpin(self, path):
        self.cache.unpin(path)
        self.pinned_folders.discard(path.rstrip("/"))

    def is_pinned(self, path):
        return self.cache.is_pinned(path)

    def edit_locally(self, path, data, base_version=None):
        entry = self.cache.get(path)
        if base_version is None:
            base_version = entry.version if entry is not None else self.mirror.version(path)
        if base_version is None:
            base_version = 0
        self.cache.set_locally_modified(path, data, base_version)
        self.journal.add_edit(path, data, base_version)

    def tombstone(self, path, base_version):
        self.journal.add_tombstone(path, base_version)

    def evict(self):
        return self.cache.evict(acknowledged=self.mirror.acknowledged)

    def upload_edits(self):
        return self.journal.upload(self.home, self.cache, self.mirror)
