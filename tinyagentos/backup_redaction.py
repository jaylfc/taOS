"""Keep secrets out of the downloadable backup, and keep them on restore.

``POST /api/backup`` produces a file meant to leave the box. Its copy of
``config.yaml`` therefore carries the redaction marker in place of every
secret value; the structure (keys, list entries, non-secret settings) is
kept, so the backup restores.

What counts as a secret (matched like ``tinyagentos.log_redaction``):

* any non-empty string or number under a secret-named key (``api_key``,
  ``token``, ``llm_key``, ``password``, ``pin`` ...; whole-word, so
  ``keyboard_layout`` is not a key);
* every value in an ``env`` mapping except locale, timezone and terminal
  names (an innocent variable name says nothing about its value);
* a webhook ``url`` (the URL is the credential);
* credential shapes inside any other string: PEM blocks, connection-string
  passwords, provider key and JWT shapes, Discord/Slack webhook paths.

On restore, ``merge_restored_config`` puts the restoring install's current
value back wherever the backup holds the marker, matching list entries by
``name``/``id``, else by position only when every non-redacted field agrees. A secret the install does not have is left
empty and its path reported, never written as the literal marker. Backups
made before this change carry real values and restore unchanged.
"""
from __future__ import annotations

import io
import re
import tarfile
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

import yaml

from tinyagentos.log_redaction import (
    _CONN_STR_RE,
    _PEM_RE,
    _SENSITIVE_KEYS,
    _TOKEN_SHAPE_RE,
    PLACEHOLDER,
)

_SECRET_WORDS = frozenset(k.lower() for k in _SENSITIVE_KEYS) | {"key", "pin", "hash", "salt"}
_ENV_KEEP = frozenset({"LANG", "LANGUAGE", "TZ", "TERM"})
_WEBHOOK_URL_RE = re.compile(
    r"(?P<pre>https://(?:discord\.com|discordapp\.com)/api/webhooks/"
    r"|https://hooks\.slack\.com/services/)(?P<secret>\S+)"
)
_SPLIT_RE = re.compile(r"[^A-Za-z0-9]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _is_secret_key(key: str) -> bool:
    if key.lower() in _SECRET_WORDS:
        return True
    tokens = [t.lower() for part in _SPLIT_RE.split(key) for t in _CAMEL_RE.split(part) if t]
    if any(t in _SECRET_WORDS for t in tokens):
        return True
    return any(f"{a}_{b}" in _SECRET_WORDS for a, b in pairwise(tokens))


def _always_secret(parent: str, key: str) -> bool:
    """Env values (bar locale/zone/terminal) and webhook URLs, whatever the name."""
    if parent == "env":
        return key not in _ENV_KEEP and not key.startswith("LC_")
    return parent == "webhooks[]" and key == "url"


def _mask_shapes(text: str) -> str:
    text = _PEM_RE.sub(lambda m: m.group("begin") + PLACEHOLDER + m.group("end"), text)
    text = _CONN_STR_RE.sub(lambda m: m.group("pre") + PLACEHOLDER + m.group("post"), text)
    text = _WEBHOOK_URL_RE.sub(lambda m: m.group("pre") + PLACEHOLDER, text)
    return _TOKEN_SHAPE_RE.sub(PLACEHOLDER, text)


def _redact(value: Any, path: str, out: list[str], *, secret: bool = False,
            parent: str = "") -> Any:
    if isinstance(value, dict):
        res = {}
        for k, v in value.items():
            ks = str(k)
            child = f"{path}.{ks}" if path else ks
            is_secret = secret or _always_secret(parent, ks) or _is_secret_key(ks)
            res[k] = _redact(v, child, out, secret=is_secret, parent=ks)
        return res
    if isinstance(value, list):
        item_parent = f"{parent}[]" if parent else ""
        return [
            _redact(v, f"{path}[{i}]", out, secret=secret, parent=item_parent)
            for i, v in enumerate(value)
        ]
    if isinstance(value, str) and value:
        if secret:
            out.append(path)
            return PLACEHOLDER
        masked = _mask_shapes(value)
        if masked != value:
            out.append(path)
        return masked
    if secret and isinstance(value, (int, float)) and not isinstance(value, bool):
        out.append(path)  # a numeric PIN or code is a secret too
        return PLACEHOLDER
    return value


def redact_config(data: Any) -> tuple[Any, list[str]]:
    """Return a redacted copy of a loaded config and the redacted paths."""
    paths: list[str] = []
    return _redact(data, "", paths), paths


def redacted_config_bytes(config_path: Path) -> bytes:
    data = yaml.safe_load(config_path.read_text()) or {}
    redacted, _ = redact_config(data)
    return yaml.safe_dump(redacted, sort_keys=False).encode()


def _match(item: Any, live: list, index: int) -> Any:
    if isinstance(item, dict):
        for ident in ("name", "id"):
            if ident in item:
                for cand in live:
                    if isinstance(cand, dict) and cand.get(ident) == item[ident]:
                        return cand
                return None
        # No identity (webhooks): reuse the entry at the same position only
        # when every non-redacted field agrees, so one hook's secret never
        # lands on another hook after the list was edited.
        cand = live[index] if index < len(live) else None
        if not isinstance(cand, dict):
            return None
        same = all(cand.get(k) == v for k, v in item.items() if not _has_marker(v))
        return cand if same else None
    return live[index] if index < len(live) else None


def _has_marker(value: Any) -> bool:
    if isinstance(value, str):
        return PLACEHOLDER in value
    if isinstance(value, dict):
        return any(_has_marker(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_marker(v) for v in value)
    return False


def _merge(backup: Any, live: Any, path: str, missing: list[str]) -> Any:
    if isinstance(backup, dict):
        live_d = live if isinstance(live, dict) else {}
        return {
            k: _merge(v, live_d.get(k), f"{path}.{k}" if path else str(k), missing)
            for k, v in backup.items()
        }
    if isinstance(backup, list):
        live_l = live if isinstance(live, list) else []
        return [
            _merge(v, _match(v, live_l, i), f"{path}[{i}]", missing)
            for i, v in enumerate(backup)
        ]
    if isinstance(backup, str) and PLACEHOLDER in backup:
        if live not in (None, "") and not isinstance(live, (dict, list)) and not _has_marker(live):
            return live  # the install's own value, string or number
        missing.append(path)
        return ""
    return backup


def merge_restored_config(staged: Path, live: Path) -> list[str]:
    """Fill redacted values in the staged config.yaml from the live one.

    Rewrites *staged* in place when it carries the marker. Returns the
    paths of secrets the live config could not supply (left empty).
    """
    text = staged.read_text()
    if PLACEHOLDER not in text:
        return []
    backup = yaml.safe_load(text) or {}
    current: Any = {}
    if live.exists():
        current = yaml.safe_load(live.read_text()) or {}
    missing: list[str] = []
    merged = _merge(backup, current, "", missing)
    staged.write_text(yaml.safe_dump(merged, sort_keys=False))
    return missing


def build_backup_archive(data_dir: Path) -> io.BytesIO:
    """The ``POST /api/backup`` tar.gz: config (redacted), app state, catalogue."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in ["config.yaml", "installed.json", "hardware.json"]:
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
