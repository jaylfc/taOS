"""Worker-hosted service manifest (one JSON file per service).

Parsed strictly. Bad files are skipped by the loader (never fatal).
"""
from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SERVICE_ID_PREFIX = "svc-"
DEFAULT_RECONNECT_GRACE_S = 25
DEFAULT_HOLD_GRACE_S = 60


class ManifestError(ValueError):
    pass


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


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
        if url is not None and (not isinstance(url, str) or not url.startswith(("http://127.0.0.1", "http://localhost", "http://[::1]"))):
            raise ManifestError("local url must be loopback http")
        if uds is not None and (not isinstance(uds, str) or not uds):
            raise ManifestError("local uds must be a non-empty path")
        return cls(url=url, uds=uds)


@dataclass(frozen=True)
class ServiceCtl:
    local: str
    token_file: str
    hold_grace_s: int = DEFAULT_HOLD_GRACE_S

    @classmethod
    def from_dict(cls, raw: dict, *, reconnect_grace_s: int) -> "ServiceCtl":
        if not isinstance(raw, dict):
            raise ManifestError("ctl must be an object")
        local = raw.get("local")
        token_file = raw.get("token_file")
        hold = raw.get("hold_grace_s", DEFAULT_HOLD_GRACE_S)
        if not isinstance(local, str) or not local:
            raise ManifestError("ctl.local required")
        if not isinstance(token_file, str) or not token_file:
            raise ManifestError("ctl.token_file required")
        if isinstance(hold, bool) or not isinstance(hold, int) or hold <= reconnect_grace_s:
            raise ManifestError("hold_grace_s must be greater than reconnect_grace_s")
        return cls(local=local, token_file=token_file, hold_grace_s=hold)


@dataclass(frozen=True)
class ServiceManifest:
    id: str
    label: str
    kind: str
    capabilities: list[str]
    cards: list[str]
    local: ServiceLocal
    ctl: ServiceCtl | None
    hold_grace_s: int
    allowlist: list[dict] = field(default_factory=list)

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
        hold = raw.get("hold_grace_s", DEFAULT_HOLD_GRACE_S)
        allow = raw.get("allowlist", [])
        if not isinstance(sid, str) or not sid.startswith(SERVICE_ID_PREFIX):
            raise ManifestError("id must start with svc-")
        if "/" in sid or " " in sid:
            raise ManifestError("id is invalid")
        if not isinstance(label, str) or not label:
            raise ManifestError("label required")
        if not isinstance(kind, str) or not kind:
            raise ManifestError("kind required")
        if not _is_str_list(caps) or not _is_str_list(cards):
            raise ManifestError("capabilities/cards must be string lists")
        if isinstance(hold, bool) or not isinstance(hold, int) or hold <= reconnect_grace_s:
            raise ManifestError("hold_grace_s must be greater than reconnect_grace_s")
        if not isinstance(allow, list):
            raise ManifestError("allowlist must be a list")
        ctl = ServiceCtl.from_dict(ctl_raw, reconnect_grace_s=reconnect_grace_s) if ctl_raw is not None else None
        return cls(id=sid, label=label, kind=kind, capabilities=list(caps), cards=list(cards),
                   local=ServiceLocal.from_dict(local), ctl=ctl, hold_grace_s=hold, allowlist=list(allow))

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
    if not directory.exists():
        return out
    for p in sorted(directory.iterdir()):
        if not p.is_file() or p.suffix != ".json":
            continue
        try:
            st = p.stat()
            if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise ManifestError("manifest must be mode 0600")
            raw = json.loads(p.read_text(encoding="utf-8"))
            out.append(ServiceManifest.from_dict(raw, reconnect_grace_s=reconnect_grace_s))
        except Exception:
            # bad file skipped with log line, never fatal
            import logging
            logging.getLogger(__name__).warning("skipping bad worker service manifest %s", p, exc_info=True)
    return out


def write_manifest(directory: Path, manifest: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    path = directory / f"{manifest['id']}.json"
    data = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(path, 0o600)
    return path
