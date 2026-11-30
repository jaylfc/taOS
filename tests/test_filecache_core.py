"""File cache engine core tests against a fake home.

The home is an in-memory object with list/read/write/version calls and a
change feed (changes since N).  The cache directory is a temp dir whose free
space is injectable.  One test per invariant plus pin, folder pin with a new
file, the 15 percent eviction order and the stale refresh.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest

from tinyagentos.filecache import (
    CACHED,
    LOCALLY_MODIFIED,
    PINNED,
    PLACEHOLDER,
    ContentCache,
    EditJournal,
    FileCache,
    MetadataMirror,
)


class UnreachableHome(Exception):
    """The home cannot be reached (offline)."""


class ConflictError(Exception):
    """The home rejected a write because its version moved past the base."""


class FakeHome:
    """In-memory home with list/read/write/version calls and a change feed."""

    def __init__(self):
        self.files: dict[str, dict] = {}
        self.change_log: list[dict] = []
        self.reachable = True

    def version(self, path):
        entry = self.files.get(path)
        if entry is None:
            return None
        return entry["version"]

    def hash(self, path):
        entry = self.files.get(path)
        if entry is None:
            return None
        return hashlib.sha256(entry["content"]).hexdigest()

    def read(self, path):
        if not self.reachable:
            raise UnreachableHome(path)
        entry = self.files.get(path)
        if entry is None:
            raise FileNotFoundError(path)
        return entry["content"]

    def list(self, path):
        if not self.reachable:
            raise UnreachableHome(path)
        prefix = path.rstrip("/")
        result = []
        for p in self.files:
            if p == prefix:
                result.append({"path": p})
            elif p.startswith(prefix + "/"):
                rest = p[len(prefix) + 1:]
                if "/" not in rest:
                    result.append({"path": p})
        return result

    def write(self, path, data, base_version=None):
        if not self.reachable:
            raise UnreachableHome(path)
        current = self.version(path)
        if current is not None and base_version is not None and current != base_version:
            raise ConflictError(path, current, base_version)
        version = 1 if current is None else current + 1
        self.files[path] = {"content": data, "version": version}
        self.change_log.append(
            {
                "path": path,
                "op": "put",
                "size": len(data),
                "mtime": time.time(),
                "hash": self.hash(path),
                "version": version,
            }
        )
        return version

    def delete(self, path):
        if not self.reachable:
            raise UnreachableHome(path)
        current = self.version(path)
        if current is None:
            raise FileNotFoundError(path)
        del self.files[path]
        self.change_log.append({"path": path, "op": "delete", "version": current})

    def changes(self, since):
        return [change for change in self.change_log if change["version"] > since]

    def add(self, path, content, version):
        self.files[path] = {"content": content, "version": version}
        self.change_log.append(
            {
                "path": path,
                "op": "put",
                "size": len(content),
                "mtime": time.time(),
                "hash": self.hash(path),
                "version": version,
            }
        )


def make_filecache(home, tmp_path, free_space=None, total_space=None):
    return FileCache(
        home,
        tmp_path / "cache",
        free_space=free_space,
        total_space=total_space,
    )


class TestInvariantI1:
    def test_never_evict_content_not_acknowledged_at_exact_version(self, tmp_path):
        home = FakeHome()
        home.add("a.txt", b"hello", version=5)
        fcache = make_filecache(home, tmp_path, total_space=1000, free_space=100)
        fcache.refresh_from_home()
        # The cache holds version 7 with a hash the home has not acknowledged.
        fcache.cache.set_cached("a.txt", b"hello", 5, 1.0, "wrong-hash", 7)
        fcache.cache.free_space = 100
        evicted = fcache.evict()
        assert evicted == []
        assert fcache.cache.get("a.txt").state == CACHED
        assert fcache.cache.get("a.txt").version == 7

    def test_locally_modified_file_never_evicted(self, tmp_path):
        home = FakeHome()
        home.add("b.txt", b"hello", version=3)
        fcache = make_filecache(home, tmp_path, total_space=1000, free_space=100)
        fcache.refresh_from_home()
        fcache.cache.set_locally_modified("b.txt", b"edit", base_version=3)
        fcache.cache.free_space = 100
        evicted = fcache.evict()
        assert evicted == []
        assert fcache.cache.get("b.txt").state == LOCALLY_MODIFIED


class TestInvariantI2:
    def test_placeholder_never_uploaded(self, tmp_path):
        home = FakeHome()
        fcache = make_filecache(home, tmp_path)
        fcache.cache.set_placeholder("p.txt", 5, 1.0, "hash", 2)
        assert fcache.cache.get("p.txt").state == PLACEHOLDER
        assert fcache.cache.get("p.txt") not in fcache.cache.uploadable()
        assert fcache.upload_edits() == []

    def test_locally_modified_file_uploaded_with_base_version(self, tmp_path):
        home = FakeHome()
        home.add("m.txt", b"data", version=1)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        fcache.edit_locally("m.txt", b"edit", base_version=1)
        entry = fcache.cache.get("m.txt")
        assert entry.state == LOCALLY_MODIFIED
        assert entry.base_version == 1
        assert entry in fcache.cache.uploadable()
        home.reachable = True
        outcomes = fcache.upload_edits()
        assert outcomes == [("uploaded", "m.txt", 2)]
        assert fcache.journal.queue == []
        assert fcache.cache.get("m.txt").state == CACHED


class TestInvariantI3:
    def test_delete_is_explicit_tombstone_never_inferred_from_eviction(self, tmp_path):
        home = FakeHome()
        home.add("d.txt", b"data", version=1)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        fcache.cache.set_cached("d.txt", b"data", 4, 1.0, home.hash("d.txt"), 1)
        fcache.cache.free_space = 10
        fcache.cache.total_space = 1000
        fcache.evict()
        assert fcache.cache.get("d.txt").state == PLACEHOLDER
        # Eviction never infers a delete: no tombstone is queued.
        assert fcache.journal.queue == []
        # An explicit tombstone carries a base version.
        fcache.tombstone("d.txt", base_version=1)
        tombstone = fcache.journal.queue[0]
        assert tombstone["op"] == "delete"
        assert tombstone["path"] == "d.txt"
        assert tombstone["base_version"] == 1
        assert isinstance(tombstone["added_at"], float)


class TestInvariantI4:
    def test_offline_edits_queue_and_upload_when_home_returns(self, tmp_path):
        home = FakeHome()
        home.add("m.txt", b"data", version=1)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        home.reachable = False
        fcache.edit_locally("m.txt", b"offline edit", base_version=1)
        assert len(fcache.journal.queue) == 1
        assert fcache.cache.get("m.txt").state == LOCALLY_MODIFIED
        home.reachable = True
        outcomes = fcache.upload_edits()
        assert outcomes == [("uploaded", "m.txt", 2)]
        assert home.files["m.txt"]["content"] == b"offline edit"
        assert fcache.journal.queue == []
        assert fcache.cache.get("m.txt").state == CACHED


class TestInvariantI5:
    def test_conflicts_keep_both_nothing_lost(self, tmp_path):
        home = FakeHome()
        home.add("c.txt", b"home version", version=1)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        fcache.edit_locally("c.txt", b"local edit", base_version=1)
        # The home moves past the edit's base version.
        home.write("c.txt", b"home v2", base_version=1)
        assert home.version("c.txt") == 2
        outcomes = fcache.upload_edits()
        assert len(outcomes) == 1
        assert outcomes[0][0] == "conflict"
        assert outcomes[0][1] == "c.txt"
        # Home's version wins at the path.
        assert home.version("c.txt") == 2
        assert home.files["c.txt"]["content"] == b"home v2"
        # The local edit is stored beside it, nothing is lost.
        conflict_paths = [p for p in home.files if "(conflict," in p]
        assert len(conflict_paths) == 1
        assert home.files[conflict_paths[0]]["content"] == b"local edit"
        assert fcache.journal.queue == []


class TestPin:
    def test_pin_keeps_file_available(self, tmp_path):
        home = FakeHome()
        home.add("f.txt", b"content", version=1)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        fcache.cache.set_cached("f.txt", b"content", 7, 1.0, home.hash("f.txt"), 1)
        fcache.pin("f.txt")
        assert fcache.is_pinned("f.txt")
        # A pinned file is refreshed when the home moves, not dropped.
        home.write("f.txt", b"new content", base_version=1)
        fcache.refresh_from_home()
        entry = fcache.cache.get("f.txt")
        assert entry.state == PINNED
        assert entry.version == 2


class TestFolderPin:
    def test_folder_pin_downloads_new_files_as_they_appear(self, tmp_path):
        home = FakeHome()
        home.add("docs/a.txt", b"a", version=1)
        home.add("docs/b.txt", b"b", version=2)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        fcache.cache.set_cached("docs/a.txt", b"a", 1, 1.0, home.hash("docs/a.txt"), 1)
        fcache.cache.set_cached("docs/b.txt", b"b", 1, 1.0, home.hash("docs/b.txt"), 2)
        fcache.pin_folder("docs")
        assert fcache.is_pinned("docs/a.txt")
        assert fcache.is_pinned("docs/b.txt")
        # A new file in a pinned folder is downloaded as it appears.
        home.add("docs/new.txt", b"new", version=3)
        fcache.refresh_from_home()
        entry = fcache.cache.get("docs/new.txt")
        assert entry is not None
        assert entry.state == PINNED
        assert entry.version == 3


class TestEvictionOrder:
    def test_fifteen_percent_eviction_is_lru_and_respects_acks(self, tmp_path):
        home = FakeHome()
        home.add("old.txt", b"x" * 40, version=1)
        home.add("mid.txt", b"x" * 40, version=2)
        home.add("new.txt", b"x" * 40, version=3)
        home.add("pinned.txt", b"x" * 40, version=4)
        fcache = make_filecache(home, tmp_path, total_space=1000, free_space=50)
        fcache.refresh_from_home()
        for path, version in (("old.txt", 1), ("mid.txt", 2), ("new.txt", 3), ("pinned.txt", 4)):
            fcache.cache.set_cached(path, b"x" * 40, 40, 1.0, home.hash(path), version)
        fcache.cache.entries["old.txt"].accessed_at = 1.0
        fcache.cache.entries["mid.txt"].accessed_at = 2.0
        fcache.cache.entries["new.txt"].accessed_at = 3.0
        fcache.cache.entries["pinned.txt"].accessed_at = 0.5
        fcache.cache.pin("pinned.txt")
        fcache.cache.free_space = 50
        evicted = fcache.evict()
        # 5 percent free is below 15 percent: evict oldest acknowledged
        # content first; pinned content is never evicted.
        assert evicted == ["old.txt", "mid.txt", "new.txt"]
        fcache.cache.free_space = 50 + 3 * 40
        assert not fcache.cache.needs_eviction()
        assert fcache.cache.get("pinned.txt").state == PINNED


class TestStaleHandling:
    def test_stale_cached_file_drops_back_to_placeholder(self, tmp_path):
        home = FakeHome()
        home.add("s.txt", b"v1", version=1)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        fcache.cache.set_cached("s.txt", b"v1", 2, 1.0, home.hash("s.txt"), 1)
        home.write("s.txt", b"v2", base_version=1)
        fcache.refresh_from_home()
        entry = fcache.cache.get("s.txt")
        assert entry.state == PLACEHOLDER
        assert entry.version == 2

    def test_stale_pinned_file_is_refreshed(self, tmp_path):
        home = FakeHome()
        home.add("p.txt", b"v1", version=1)
        fcache = make_filecache(home, tmp_path)
        fcache.refresh_from_home()
        fcache.cache.set_pinned("p.txt", b"v1", 2, 1.0, home.hash("p.txt"), 1)
        home.write("p.txt", b"v2", base_version=1)
        fcache.refresh_from_home()
        entry = fcache.cache.get("p.txt")
        assert entry.state == PINNED
        assert entry.version == 2


class TestMirror:
    def test_mirror_updated_from_change_feed(self, tmp_path):
        home = FakeHome()
        home.add("a.txt", b"hello", version=1)
        home.add("b.txt", b"world", version=2)
        mirror = MetadataMirror(home)
        changes = mirror.update(since=0)
        assert len(changes) == 2
        assert mirror.version("a.txt") == 1
        assert mirror.version("b.txt") == 2
        assert mirror.acknowledged("a.txt", 1, home.hash("a.txt")) is True
        assert mirror.acknowledged("a.txt", 1, "wrong") is False
        assert mirror.acknowledged("missing", 1, "x") is False


class TestContentCache:
    def test_uploadable_excludes_placeholders(self, tmp_path):
        cache = ContentCache(tmp_path / "cache")
        cache.set_placeholder("p.txt", 5, 1.0, "hash", 2)
        cache.set_cached("c.txt", b"data", 4, 1.0, "hash", 3)
        assert cache.uploadable() == []
        cache.set_locally_modified("m.txt", b"edit", base_version=3)
        assert len(cache.uploadable()) == 1
        assert cache.uploadable()[0].path == "m.txt"

    def test_distinct_paths_a_slash_b_and_a_underscore_underscore_b(self, tmp_path):
        cache = ContentCache(tmp_path / "cache")
        cache.set_cached("a/b", b"content-a-slash-b", 16, 1.0, "hash1", 1)
        cache.set_cached("a__b", b"content-a-underscore-b", 20, 1.0, "hash2", 1)
        entry1 = cache.get("a/b")
        entry2 = cache.get("a__b")
        assert entry1 is not None
        assert entry2 is not None
        assert entry1.hash != entry2.hash
        # Physical files must be distinct
        local1 = cache._content_path("a/b")
        local2 = cache._content_path("a__b")
        assert local1 != local2
        assert local1.read_bytes() == b"content-a-slash-b"
        assert local2.read_bytes() == b"content-a-underscore-b"

    def test_invalid_paths_rejected(self, tmp_path):
        cache = ContentCache(tmp_path / "cache")
        invalid_paths = ["..", ".", "", "/abs"]
        for bad in invalid_paths:
            with pytest.raises(ValueError):
                cache._content_path(bad)
            # Ensure nothing was written outside cache_dir
            for p in (tmp_path / "cache").rglob("*"):
                assert p.is_relative_to(tmp_path / "cache")
