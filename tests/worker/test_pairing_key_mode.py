"""The worker signing key is never on disk with a mode wider than 0600.

save_signing_key used to write the file with the process umask (0644 under
the default 0022) and chmod it afterwards, so the key was briefly readable by
every local account. It must be created 0600 from the start.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes only")


def test_key_is_created_0600_without_relying_on_a_later_chmod(tmp_path, monkeypatch):
    from tinyagentos.worker import pairing

    # Any later permission change is a no-op, so the mode must come from the
    # file's creation.
    monkeypatch.setattr(Path, "chmod", lambda self, mode, **kw: None)
    monkeypatch.setattr(os, "chmod", lambda *a, **kw: None)
    monkeypatch.setattr(os, "fchmod", lambda *a, **kw: None)
    old = os.umask(0o022)
    try:
        pairing.save_signing_key(tmp_path, b"\x01" * 32)
    finally:
        os.umask(old)
    mode = pairing.key_path(tmp_path).stat().st_mode & 0o777
    assert mode == 0o600, oct(mode)


def test_overwriting_a_wider_existing_key_file_ends_0600(tmp_path):
    from tinyagentos.worker import pairing

    p = pairing.key_path(tmp_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"old")
    p.chmod(0o644)
    pairing.save_signing_key(tmp_path, b"\x02" * 32)
    assert p.read_bytes() == b"\x02" * 32
    assert p.stat().st_mode & 0o777 == 0o600


def test_an_empty_stored_key_counts_as_no_key(tmp_path):
    """An empty key file (a failed earlier write) must not block re-pairing."""
    from tinyagentos.worker import pairing

    p = pairing.key_path(tmp_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")
    assert pairing.load_signing_key(tmp_path) is None
