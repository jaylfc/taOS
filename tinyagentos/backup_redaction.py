"""Keep secrets out of the downloadable backup.

``POST /api/backup`` produces a file meant to leave the box. Its copy of
``config.yaml`` therefore carries the redaction marker in place of every
secret; the structure (list entries, non-secret settings) is kept, so the
backup restores (``backup_restore`` puts this machine's own secrets back).

What counts as a secret is decided in ``secret_names`` (by the key a value
stands under) and ``secret_scrub`` (inside text: addresses, commands,
``name: value``, key shapes). The settings export uses the same two modules.
"""
from __future__ import annotations

import io
import tarfile
import time
from pathlib import Path
from typing import Any

import yaml

from tinyagentos.log_redaction import PLACEHOLDER
from tinyagentos.secret_names import places_in_mapping
from tinyagentos.secret_scrub import mask_at, mask_text, places_in_list


def _free_key(key: Any, taken: dict) -> Any:
    """*key*, numbered when two keys look the same once masked."""
    if key not in taken:
        return key
    n = 2
    while f"{key} ({n})" in taken:
        n += 1
    return f"{key} ({n})"


def _redact(value: Any, path: str, out: list[str], place: str = "") -> Any:
    if isinstance(value, dict):
        res: dict = {}
        for (k, v), where in zip(value.items(), places_in_mapping(place, value).values()):
            shown = _free_key(mask_text(k) if isinstance(k, str) else k, res)
            child = f"{path}.{shown}" if path else str(shown)
            if shown != k:
                out.append(child)
            res[shown] = _redact(v, child, out, where)
        return res
    if isinstance(value, (list, tuple)):
        return [_redact(v, f"{path}[{i}]", out, where)
                for i, (v, where) in enumerate(zip(value, places_in_list(place, value)))]
    if value is None or isinstance(value, bool) or value == "":
        return value
    if isinstance(value, str):
        masked = mask_at(place, value)
    else:  # a numeric PIN or code is a secret too; binary data always is
        masked = PLACEHOLDER if place == "secret" or isinstance(value, bytes) else value
    if masked != value:
        out.append(path)
    return masked


def redact_config(data: Any) -> tuple[Any, list[str]]:
    """Return a redacted copy of a loaded config and the redacted paths.

    Entries keep their number and order, so the copy can be walked next to
    the original (``backup_restore`` relies on it).
    """
    paths: list[str] = []
    return _redact(data, "", paths), paths


def redacted_config_bytes(config_path: Path) -> bytes:
    data = yaml.safe_load(config_path.read_text()) or {}
    redacted, _ = redact_config(data)
    return yaml.safe_dump(redacted, sort_keys=False).encode()


def build_backup_archive(data_dir: Path) -> io.BytesIO:
    """The ``POST /api/backup`` tar.gz: config (redacted), app state, catalogue."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in ["config.yaml", "installed.json", "hardware.json", "controller-id"]:
            path = data_dir / name
            if not path.exists():
                continue
            if name == "config.yaml":
                raw = redacted_config_bytes(path)
                info = tarfile.TarInfo(f"backup/{name}")
                info.size = len(raw)
                info.mode = 0o600
                info.mtime = int(time.time())
                tar.addfile(info, io.BytesIO(raw))
            else:
                tar.add(str(path), arcname=f"backup/{name}")
        catalog_dir = data_dir.parent / "app-catalog"
        if catalog_dir.exists():
            tar.add(str(catalog_dir), arcname="backup/app-catalog")
    buf.seek(0)
    return buf
