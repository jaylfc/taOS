"""Offline edit journal: edits queued while the home is unreachable."""
from __future__ import annotations

import hashlib
import time
from datetime import datetime

from .model import LOCALLY_MODIFIED


class EditJournal:
    """Queue of edits and tombstones made while the home is unreachable.

    Each edit carries its base version so uploads can detect when the home
    has moved past it and keep both sides as a conflict.
    """

    def __init__(self, device_id):
        self.device_id = device_id
        self.queue: list[dict] = []

    def add_edit(self, path, data, base_version):
        self.queue.append(
            {
                "op": "edit",
                "path": path,
                "data": data,
                "base_version": base_version,
                "added_at": time.time(),
            }
        )

    def add_tombstone(self, path, base_version):
        self.queue.append(
            {
                "op": "delete",
                "path": path,
                "base_version": base_version,
                "added_at": time.time(),
            }
        )

    def _conflict_name(self, path):
        head, sep, name = path.rpartition("/")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        conflict = f"{name} (conflict, {self.device_id}, {stamp})"
        return f"{head}/{conflict}" if sep else conflict

    def upload(self, home, cache, mirror):
        """Upload queued edits to the home.

        Returns a list of outcomes: ("uploaded", path, new_version),
        ("deleted", path, version) or ("conflict", path, conflict_name).
        The queue is drained either way -- nothing is lost: on conflict the
        edit is stored beside the home's version as
        '<name> (conflict, <device>, <date>)'.
        """
        outcomes = []
        for edit in list(self.queue):
            path = edit["path"]
            home_version = home.version(path)
            if edit["op"] == "delete":
                if home_version == edit["base_version"]:
                    home.delete(path)
                    cache.set_placeholder(path, 0, 0.0, "", 0)
                    outcomes.append(("deleted", path, home_version))
                else:
                    outcomes.append(("conflict", path, self._conflict_name(path)))
                self.queue.remove(edit)
                continue
            if home_version == edit["base_version"]:
                new_version = home.write(path, edit["data"], edit["base_version"])
                data = home.read(path)
                size = len(data)
                hash = hashlib.sha256(data).hexdigest()
                cache.set_cached(path, data, size, time.time(), hash, new_version)
                outcomes.append(("uploaded", path, new_version))
            else:
                conflict = self._conflict_name(path)
                home.write(conflict, edit["data"], None)
                entry = cache.entries.get(path)
                if entry is not None and entry.state == LOCALLY_MODIFIED:
                    home_version = home.version(path)
                    data = home.read(path)
                    cache.set_cached(
                        path,
                        data,
                        len(data),
                        time.time(),
                        hashlib.sha256(data).hexdigest(),
                        home_version,
                    )
                outcomes.append(("conflict", path, conflict))
            self.queue.remove(edit)
        return outcomes
