"""Content cache on local disk: placeholder, cached, pinned, locally-modified."""
from __future__ import annotations

import hashlib
import posixpath
import shutil
import time
from pathlib import Path

from .model import CACHED, LOCALLY_MODIFIED, PINNED, PLACEHOLDER, CacheEntry

EVICTION_THRESHOLD = 0.15


class ContentCache:
    """Local content cache.

    Entries live in one of four states: placeholder (metadata only), cached,
    pinned (always available) or locally-modified.  Eviction drops the least
    recently used acknowledged content first when free space drops below 15
    percent.
    """

    def __init__(self, cache_dir, free_space=None, total_space=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.entries: dict[str, CacheEntry] = {}
        self._free_space = free_space
        self._total_space = total_space

    @property
    def free_space(self):
        if self._free_space is not None:
            return self._free_space
        return shutil.disk_usage(self.cache_dir).free

    @free_space.setter
    def free_space(self, value):
        self._free_space = value

    @property
    def total_space(self):
        if self._total_space is not None:
            return self._total_space
        return shutil.disk_usage(self.cache_dir).total

    @total_space.setter
    def total_space(self, value):
        self._total_space = value

    def needs_eviction(self):
        total = self.total_space
        if total <= 0:
            return False
        return self.free_space / total < EVICTION_THRESHOLD

    def _content_path(self, path):
        if not path:
            raise ValueError("empty path")
        if path.startswith("/"):
            raise ValueError("absolute path not allowed")
        norm = posixpath.normpath(path)
        if norm == "." or norm.startswith(".."):
            raise ValueError("path escapes cache directory")
        for part in norm.split("/"):
            if part == "." or part == "..":
                raise ValueError("path escapes cache directory")
        digest = hashlib.sha256(norm.encode()).hexdigest()
        return self.cache_dir / digest

    def _write_local(self, path, data):
        local = self._content_path(path)
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)

    def _remove_local(self, path):
        local = self._content_path(path)
        try:
            local.unlink()
        except FileNotFoundError:
            pass

    def get(self, path):
        return self.entries.get(path)

    def touch(self, path):
        entry = self.entries.get(path)
        if entry is not None:
            entry.accessed_at = time.time()

    def is_pinned(self, path):
        entry = self.entries.get(path)
        return entry is not None and entry.state == PINNED

    def set_placeholder(self, path, size, mtime, hash, version):
        self._remove_local(path)
        self.entries[path] = CacheEntry(
            path=path,
            state=PLACEHOLDER,
            size=size,
            mtime=mtime,
            hash=hash,
            version=version,
        )

    def set_cached(self, path, data, size, mtime, hash, version):
        self._write_local(path, data)
        self.entries[path] = CacheEntry(
            path=path,
            state=CACHED,
            size=size,
            mtime=mtime,
            hash=hash,
            version=version,
            accessed_at=time.time(),
        )

    def set_pinned(self, path, data, size, mtime, hash, version):
        self._write_local(path, data)
        self.entries[path] = CacheEntry(
            path=path,
            state=PINNED,
            size=size,
            mtime=mtime,
            hash=hash,
            version=version,
            accessed_at=time.time(),
        )

    def set_locally_modified(self, path, data, base_version):
        self._write_local(path, data)
        size = len(data)
        hash = hashlib.sha256(data).hexdigest()
        self.entries[path] = CacheEntry(
            path=path,
            state=LOCALLY_MODIFIED,
            size=size,
            mtime=time.time(),
            hash=hash,
            version=0,
            base_version=base_version,
            accessed_at=time.time(),
        )

    def pin(self, path):
        entry = self.entries.get(path)
        if entry is not None and entry.state == CACHED:
            entry.state = PINNED

    def unpin(self, path):
        entry = self.entries.get(path)
        if entry is not None and entry.state == PINNED:
            entry.state = CACHED

    def pin_folder(self, folder):
        folder = folder.rstrip("/")
        for path in self.entries:
            if path == folder or path.startswith(folder + "/"):
                if self.entries[path].state == CACHED:
                    self.entries[path].state = PINNED

    def uploadable(self):
        """Entries that may be uploaded: cached or locally-modified with a base version.

        Placeholders are never uploaded.
        """
        return [
            entry
            for entry in self.entries.values()
            if entry.state in (CACHED, LOCALLY_MODIFIED)
            and entry.base_version is not None
        ]

    def evict(self, acknowledged):
        """Evict least recently used content until free space is back above 15 percent.

        `acknowledged(path, version, hash)` is true only when the home has
        acknowledged exactly this version and hash.  Never evicts pinned or
        locally-modified entries, and never content the home has not
        acknowledged at the exact version.  Returns the evicted paths,
        oldest first.
        """
        evicted = []
        while self.needs_eviction():
            candidate = None
            for entry in sorted(self.entries.values(), key=lambda entry: entry.accessed_at):
                if entry.state != CACHED:
                    continue
                if entry.base_version is not None:
                    continue
                if not acknowledged(entry.path, entry.version, entry.hash):
                    continue
                candidate = entry
                break
            if candidate is None:
                break
            self._remove_local(candidate.path)
            candidate.state = PLACEHOLDER
            candidate.local_path = None
            evicted.append(candidate.path)
        return evicted
