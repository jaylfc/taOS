"""The installer's note that it kept an older storage pool as a backup."""
from __future__ import annotations

import json
from pathlib import Path

# Marker dropped by install-worker.sh when it backs up an existing
# taos-worker-pool. The worker forwards it to the controller once on
# registration; controller materialises a notification + a workspace
# text file. Worker deletes the marker after a successful POST so it
# doesn't repeat the alert on every reconnect.
STORAGE_BACKUP_MARKER = Path("/var/lib/tinyagentos-worker/storage-backup.json")


def read_storage_backup_marker() -> dict | None:
    """Return the parsed storage-backup marker if present, else None.
    Errors swallowed -- the marker is best-effort plumbing and must not
    break worker registration."""
    try:
        if not STORAGE_BACKUP_MARKER.exists():
            return None
        return json.loads(STORAGE_BACKUP_MARKER.read_text())
    except Exception:  # noqa: BLE001
        return None


def delete_storage_backup_marker() -> None:
    try:
        STORAGE_BACKUP_MARKER.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass
