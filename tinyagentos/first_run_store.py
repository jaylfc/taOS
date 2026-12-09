"""First-run setup state store (first-run setup slice 1).

Design: /var/lib/taos-quickfix/inbox/first-run-setup-20261209.md. The taOS Setup
app and the `taos-setup --tui` fallback record the first-run choice here so the
decision survives a restart and an agent can drive (or read) setup on a person's
behalf (agent parity).

This store is deliberately small and JSON-on-disk: first-run setup happens once,
on a machine that is not yet a cluster member, so a database would be overkill.
The completion flag itself stays the existing ``.setup_complete`` marker in the
data dir (tinyagentos.first_boot), which every onboarding path already consults;
this store only records the *choice* (controller vs join) and the machine name.

Lazy init: the store opens (and creates) its file on first access, so a route
test using the sync TestClient (no lifespan) works without an explicit init step.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from threading import Lock

_VALID_MODES = ("controller", "join")

_STORE_NAME = "first_run_setup.json"


class FirstRunStore:
    """Persistent first-run setup state for one machine.

    Fields:
      mode:         None | "controller" | "join"  (the Step 1 choice)
      machine_name: str | None                    (the machine's name, set at complete)
      joined_host:  str | None                    (the controller address, when mode == join)
      completed_ts: float | None                 (when first-run setup finished)
    """

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self._path = self.data_dir / _STORE_NAME
        self._lock = Lock()

    # -- persistence ------------------------------------------------------ #

    def _ensure_parent(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict:
        if not self._path.exists():
            return {}
        try:
            with self._path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            # A corrupt or unreadable store must not brick first boot: treat it
            # as empty. The worst case is the person re-picks a choice.
            return {}

    def _write(self, data: dict) -> None:
        self._ensure_parent()
        # atomic replace: write a temp file in the same dir, then rename
        fd, tmp = tempfile.mkstemp(dir=str(self.data_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
                fh.write("\n")
            os.replace(tmp, self._path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- public API ------------------------------------------------------- #

    def _read_unlocked(self) -> dict:
        """Read the store WITHOUT taking the lock (caller already holds it)."""
        if not self._path.exists():
            return {}
        try:
            with self._path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}

    def _snapshot(self, data: dict) -> dict:
        return {
            "mode": data.get("mode"),
            "machine_name": data.get("machine_name"),
            "joined_host": data.get("joined_host"),
            "completed_ts": data.get("completed_ts"),
            # Join pairing round-trip (item 4, lead msg 10077): the code this
            # machine shows, the worker identity it announces with, and the
            # timestamp it paired (claim + signed registration) at.
            "pairing_code": data.get("pairing_code"),
            "worker_name": data.get("worker_name"),
            "worker_url": data.get("worker_url"),
            "platform": data.get("platform"),
            "paired_ts": data.get("paired_ts"),
        }

    def get(self) -> dict:
        with self._lock:
            return self._snapshot(self._read_unlocked())

    def set_mode(self, mode: str) -> dict:
        if mode not in _VALID_MODES:
            raise ValueError(f"mode must be one of {_VALID_MODES}, got {mode!r}")
        with self._lock:
            data = self._read_unlocked()
            data["mode"] = mode
            data["mode_ts"] = time.time()
            self._write(data)
            return self._snapshot(data)

    def set_machine_name(self, name: str) -> dict:
        with self._lock:
            data = self._read_unlocked()
            data["machine_name"] = name
            self._write(data)
            return self._snapshot(data)

    def set_joined_host(self, host: str) -> dict:
        with self._lock:
            data = self._read_unlocked()
            data["joined_host"] = host
            self._write(data)
            return self._snapshot(data)

    def set_pairing(self, code: str, worker_name: str, worker_url: str,
                    platform: str) -> dict:
        """Record the join pairing round-trip state (item 4, lead msg 10077).

        The code this machine shows + the worker identity it announces with, so
        the round-trip survives a restart while the controller owner decides.
        """
        with self._lock:
            data = self._read_unlocked()
            data["pairing_code"] = code
            data["worker_name"] = worker_name
            data["worker_url"] = worker_url
            data["platform"] = platform
            self._write(data)
            return self._snapshot(data)

    def mark_paired(self) -> dict:
        """Record that the join pairing completed (claim + signed registration)."""
        with self._lock:
            data = self._read_unlocked()
            data["paired_ts"] = time.time()
            self._write(data)
            return self._snapshot(data)

    def mark_completed(self, machine_name: str | None = None) -> dict:
        with self._lock:
            data = self._read_unlocked()
            if machine_name:
                data["machine_name"] = machine_name
            data["completed_ts"] = time.time()
            self._write(data)
            return self._snapshot(data)


def first_run_store_for(app) -> FirstRunStore:
    """Return the app's FirstRunStore, creating it on first access (lazy)."""
    store = getattr(app.state, "first_run", None)
    if store is None:
        store = FirstRunStore(app.state.data_dir)
        app.state.first_run = store
    return store