"""Worker-hosted service manifest (one JSON file per service).

Parsed strictly. Bad files are skipped by the loader (never fatal).
"""
from __future__ import annotations

import json
import logging
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from tinyagentos.atomic_io import atomic_write_bytes
from tinyagentos.cluster.service_limits import (
    MAX_ITEM_LEN,
    MAX_KIND_LEN,
    MAX_LABEL_LEN,
    MAX_LIST_ITEMS,
    SERVICE_ID_RE,
    valid_utf8,
)

logger = logging.getLogger(__name__)

DEFAULT_RECONNECT_GRACE_S = 25
DEFAULT_HOLD_GRACE_S = 60
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ManifestError(ValueError):
    pass


def _is_str_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= MAX_LIST_ITEMS
        and all(isinstance(x, str) and len(x) <= MAX_ITEM_LEN and valid_utf8(x) for x in value)
    )


def _require_loopback(url: str) -> None:
    """http, loopback host, a port, no user, no path other than empty or /."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise ManifestError("local url must be loopback http") from exc
    if (
        parts.scheme != "http"
        or host not in _LOOPBACK_HOSTS
        or port is None
        or parts.username is not None
        or parts.password is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise ManifestError("local url must be loopback http")


def _parse_allowlist(raw: Any) -> list[dict] | None:
    """Absent or null means the kind table. A list may only narrow that table."""
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ManifestError("allowlist must be a list")
    out: list[dict] = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {"method", "path"}:
            raise ManifestError("allowlist entry must be method and path")
        method, path = item["method"], item["path"]
        if not isinstance(method, str) or not method or not isinstance(path, str) or not path:
            raise ManifestError("allowlist entry must be method and path")
        out.append({"method": method, "path": path})
    return out


@dataclass(frozen=True)
class ServiceLocal:
    url: str | None = None
    uds: str | None = None

    @classmethod
    def from_dict(cls, raw: dict) -> "ServiceLocal":
        if not isinstance(raw, dict):
            raise ManifestError("local must be an object")
        url = raw.get("url")
        uds = raw.get("uds") or raw.get("unix")
        if (url is None) == (uds is None):
            raise ManifestError("local must set exactly one of url or uds")
        if url is not None:
            if not isinstance(url, str):
                raise ManifestError("local url must be loopback http")
            _require_loopback(url)
        if uds is not None and (not isinstance(uds, str) or not uds):
            raise ManifestError("local uds must be a non-empty path")
        return cls(url=url, uds=uds)


def _parse_ctl_local(raw: Any) -> ServiceLocal:
    """Same address rules as local: a local object, a loopback URL, or a socket path."""
    if isinstance(raw, dict):
        return ServiceLocal.from_dict(raw)
    if isinstance(raw, str) and raw:
        if "://" in raw:
            _require_loopback(raw)
            return ServiceLocal(url=raw)
        if raw.startswith("/"):
            return ServiceLocal(uds=raw)
    raise ManifestError("ctl.local required")


@dataclass(frozen=True)
class ServiceCtl:
    local: ServiceLocal
    token_file: str
    hold_grace_s: int = DEFAULT_HOLD_GRACE_S

    @classmethod
    def from_dict(cls, raw: dict, *, reconnect_grace_s: int) -> "ServiceCtl":
        if not isinstance(raw, dict):
            raise ManifestError("ctl must be an object")
        token_file = raw.get("token_file")
        hold = raw.get("hold_grace_s", DEFAULT_HOLD_GRACE_S)
        if not isinstance(token_file, str) or not token_file:
            raise ManifestError("ctl.token_file required")
        if isinstance(hold, bool) or not isinstance(hold, int) or hold <= reconnect_grace_s:
            raise ManifestError("hold_grace_s must be greater than reconnect_grace_s")
        return cls(local=_parse_ctl_local(raw.get("local")), token_file=token_file, hold_grace_s=hold)


@dataclass(frozen=True)
class ServiceManifest:
    id: str
    label: str
    kind: str
    capabilities: list[str]
    cards: list[str]
    local: ServiceLocal
    ctl: ServiceCtl | None
    allowlist: list[dict] | None = None

    @classmethod
    def from_dict(cls, raw: dict, *, reconnect_grace_s: int = DEFAULT_RECONNECT_GRACE_S) -> "ServiceManifest":
        if not isinstance(raw, dict):
            raise ManifestError("manifest must be an object")
        sid = raw.get("id")
        label = raw.get("label")
        kind = raw.get("kind")
        caps = raw.get("capabilities", [])
        cards = raw.get("cards", [])
        local = raw.get("local")
        ctl_raw = raw.get("ctl")
        # hold_grace_s lives only on ctl. A top-level copy is ignored.
        if "allowlist" not in raw:
            allow = None
        else:
            allow = _parse_allowlist(raw.get("allowlist"))
        if not isinstance(sid, str) or SERVICE_ID_RE.fullmatch(sid) is None:
            raise ManifestError("id is invalid")
        if not isinstance(label, str) or not label or len(label) > MAX_LABEL_LEN or not valid_utf8(label):
            raise ManifestError("label invalid")
        if not isinstance(kind, str) or not kind or len(kind) > MAX_KIND_LEN or not valid_utf8(kind):
            raise ManifestError("kind invalid")
        if not _is_str_list(caps) or not _is_str_list(cards):
            raise ManifestError("capabilities/cards invalid")
        ctl = ServiceCtl.from_dict(ctl_raw, reconnect_grace_s=reconnect_grace_s) if ctl_raw is not None else None
        return cls(
            id=sid, label=label, kind=kind, capabilities=list(caps), cards=list(cards),
            local=ServiceLocal.from_dict(local), ctl=ctl, allowlist=allow,
        )

    def heartbeat_record(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "capabilities": list(self.capabilities),
            "cards": list(self.cards),
            "control": self.ctl is not None,
        }


def load_manifests(directory: Path, *, reconnect_grace_s: int = DEFAULT_RECONNECT_GRACE_S) -> list[ServiceManifest]:
    out: list[ServiceManifest] = []
    seen: set[str] = set()
    if not directory.is_dir():
        return out
    for p in sorted(directory.iterdir()):
        if not p.is_file() or p.suffix != ".json":
            continue
        try:
            st = p.stat()
            if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise ManifestError("manifest must be mode 0600")
            raw = json.loads(p.read_text(encoding="utf-8"))
            manifest = ServiceManifest.from_dict(raw, reconnect_grace_s=reconnect_grace_s)
            if manifest.id in seen:
                logger.warning("duplicate service id %s", manifest.id)
                continue
            seen.add(manifest.id)
            out.append(manifest)
        except Exception:
            logger.warning("skipping bad worker service manifest %s", p.name)
    return out


def write_manifest(directory: Path, manifest: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    path = directory / f"{manifest['id']}.json"
    data = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    atomic_write_bytes(path, data, mode=0o600)
    return path
