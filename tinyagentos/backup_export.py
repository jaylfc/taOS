"""Structured backup/export bundle builder (#620, slice 1: export only).

``POST /api/backup`` ships a raw tarball of data-dir files, secrets in its
``config.yaml`` redacted (``backup_redaction``). This module builds the
other thing issue #620 asks for: a JSON bundle of the install's
configuration and data that is safe to keep, share and (in a later slice)
import, because secret values never appear in it.

Secret handling, in order of strength:

1. **Secrets-store values are never read for export.** The bundle carries
   secret *references* -- name, category, description, agent grants from
   ``SecretsStore.list()``, which never selects the value column -- so a
   future import can prompt for re-entry. The values themselves are fetched
   only to scrub the rest of the bundle (rule 3), never written to it.
2. **Secret-bearing keys are replaced wholesale**, at any depth. Which
   names count is decided in ``tinyagentos.secret_names``, shared with the
   backup download: whole words (``monkey`` does not trip ``key``), in the
   singular and the plural.
3. **String values are scrubbed.** A string containing a literal
   secrets-store value (length >= 6, log_redaction's floor) is replaced
   wholesale; otherwise ``tinyagentos.secret_scrub`` masks it in place:
   sign-in part and query values of addresses, ``--token X`` and
   ``-e NAME=X`` in commands, ``name: value`` text, and known key shapes.
   Log redaction's LAN-IP and invite-URL rules are deliberately NOT
   applied: an export that masks backend addresses cannot be restored from.
4. **Webhook addresses are credentials** and are replaced wholesale
   wherever a key names a webhook; Discord/Slack ones are masked in any
   string.
5. **Absolute paths do not leave the box.** Values under ``taosmd_dir``
   and ``workspace`` keys are rewritten relative to the data dir when
   they live under it, and reduced to their final component otherwise.
   Mapping keys that are themselves absolute paths get the same rewrite
   (after the credential scrub, so a secret-bearing path key loses its
   secret first and its host layout second).

6. **Keys and metadata are scrubbed too.** Mapping keys are output,
   and redaction paths are built from them, so a key carrying credential
   material is replaced before either is written; rewritten paths and
   the secret references' own free-text fields pass through the string
   scrub before they are stored.

7. **Env and header sections are allow-listed.** An innocent name can
   still hold a credential, so only locale, timezone and terminal variables
   and a few standard headers keep their value.

8. **Sanitised keys never silently drop an entry.** Two distinct
   source keys can sanitise to the same output key (two secret-bearing
   keys both become ``[REDACTED]``); a later collision is kept under a
   suffixed key (``[REDACTED] (2)``, ...) and the collision is recorded,
   so no value vanishes without a trace in the manifest.

The manifest flags ``contains_all_users_data`` -- the bundle holds every
account's preferences, not just the exporting admin's -- and the
serialized bundle is size-capped (``MAX_EXPORT_BYTES``), so runaway
growth fails with a clear error instead of an unbounded response.

Every redaction and every deliberate omission is recorded in the bundle's
``manifest.excluded`` list, so nothing vanishes silently. The manifest
also carries the format name/version and export time so a future import
slice can validate a bundle before applying it.
"""
from __future__ import annotations

import json
import ntpath
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tinyagentos import __version__
from tinyagentos.log_redaction import PLACEHOLDER
from tinyagentos.secret_names import places_in_mapping
from tinyagentos.secret_scrub import mask_at, mask_text, places_in_list

FORMAT = "taos-backup-export"
FORMAT_VERSION = 1

# Keys whose values are host filesystem paths. Absolute values leak the
# host layout (usernames, mount points) into a file meant to be kept and
# shared, so they are rewritten relative to the data dir or stripped.
_PATH_KEYS = frozenset({"taosmd_dir", "workspace"})
_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")

# The bundle is assembled in memory; cap the serialized size so a
# pathological install fails with a clear error instead of an unbounded
# response. Realistic bundles (config + prefs + projects) are kilobytes
# to low megabytes, so this only trips on runaway growth.
MAX_EXPORT_BYTES = 64 * 1024 * 1024


class ExportTooLargeError(ValueError):
    """The serialized export bundle exceeds MAX_EXPORT_BYTES."""

# Mirrors log_redaction's floor: a shorter known value is too likely a
# common substring to mask on.
_MIN_KNOWN_VALUE_LEN = 6

# Agent-registry fields safe to export: identity and shape, never key
# material (the registry table holds none, and this whitelist keeps it
# that way if columns are added).
_REGISTRY_FIELDS = (
    "canonical_id", "display_name", "handle", "framework", "origin",
    "role", "status", "user_id", "capabilities", "created_ts", "revoked_at",
)


def _sanitize_key(
    key: str,
    known_values: list[str] | tuple[str, ...],
) -> str:
    """Scrub a mapping key.

    Keys are part of the output, and redaction paths are built from
    them, so a key carrying credential material -- a known secret value
    used as a lookup key, a bare credential shape -- must not survive
    into either place. Ordinary keys pass through unchanged.
    """
    for val in known_values:
        if len(val) >= _MIN_KNOWN_VALUE_LEN and val in key:
            return PLACEHOLDER
    return mask_text(key)


def _sanitize_string(
    text: str,
    path: str,
    redactions: list[dict],
    known_values: list[str],
    place: str = "",
) -> str:
    for val in known_values:
        if len(val) >= _MIN_KNOWN_VALUE_LEN and val in text:
            redactions.append({
                "path": path,
                "reason": "string contains a value held in the secrets store",
            })
            return PLACEHOLDER
    cleaned = mask_at(place, text)
    if cleaned != text:
        redactions.append({
            "path": path,
            "reason": "credential-shaped content masked",
        })
    return cleaned


def _rewrite_path_parts(
    value: str,
    data_dir: str | None,
) -> tuple[str, str] | None:
    """The rewritten form of an absolute path and why, or None.

    Under the data dir the path becomes relative to it (meaningful again
    on a fresh install with a different layout); outside it, only the
    final component survives.
    """
    if not (value.startswith("/") or _DRIVE_RE.match(value)):
        return None
    if _DRIVE_RE.match(value):
        # Windows-shaped path: use ntpath rules whatever the host OS
        # is -- a POSIX basename does not split backslashes and would
        # return the whole path untouched. A relative form is only
        # computed against a Windows-shaped data dir.
        if data_dir and _DRIVE_RE.match(data_dir):
            try:
                rel = ntpath.relpath(value, data_dir)
            except ValueError:
                # Different drives (C: vs D:): no relative form exists;
                # fall through to the basename treatment.
                rel = ".."
            if rel != ".." and not rel.startswith(".." + ntpath.sep):
                return rel, "absolute path rewritten relative to the data dir"
        return (
            ntpath.basename(value.rstrip("\\/")) or value,
            "absolute path outside the data dir; reduced to its "
            "final component so the host layout is not exported",
        )
    if data_dir:
        rel = os.path.relpath(value, data_dir)
        if rel != ".." and not rel.startswith(".." + os.sep):
            return rel, "absolute path rewritten relative to the data dir"
    return (
        os.path.basename(value.rstrip("/")) or value,
        "absolute path outside the data dir; reduced to its "
        "final component so the host layout is not exported",
    )


def _rewrite_path(
    value: str,
    path: str,
    redactions: list[dict],
    data_dir: str | None,
) -> str | None:
    """Rewrite an absolute path for export, or None if *value* is not one.

    The rewrite is recorded in ``redactions`` under ``path``.
    """
    parts = _rewrite_path_parts(value, data_dir)
    if parts is None:
        return None
    rewritten, reason = parts
    redactions.append({"path": path, "reason": reason})
    return rewritten


def sanitize_for_export(
    value: Any,
    path: str,
    redactions: list[dict],
    *,
    known_values: list[str] | tuple[str, ...] = (),
    data_dir: str | None = None,
    _place: str = "",
) -> Any:
    """Return a copy of *value* with every secret removed.

    ``path`` is the dotted location used in redaction records
    (``config.backends[0].api_key``). ``redactions`` is appended to, one
    entry per redaction, each ``{"path": ..., "reason": ...}``.
    ``data_dir`` is the install's data directory, used to rewrite the
    absolute paths named in ``_PATH_KEYS`` relative to it.
    """
    if isinstance(value, dict):
        out: dict = {}
        for (k, v), place in zip(value.items(), places_in_mapping(_place, value).values()):
            safe_k = (
                _sanitize_key(k, known_values) if isinstance(k, str) else k
            )
            key_scrubbed = safe_k != k
            # A key that is itself an absolute path gets the same
            # rewrite as a path value (rule 5). The credential scrub
            # above runs first, so secret material never survives into
            # the key or the redaction paths built from it; the
            # rewritten form is scrubbed again before use, as a
            # basename can itself be a stored secret.
            path_reason: str | None = None
            if isinstance(safe_k, str):
                parts = _rewrite_path_parts(safe_k, data_dir)
                if parts is not None and parts[0] != safe_k:
                    rewritten_k, path_reason = parts
                    safe_k = _sanitize_key(rewritten_k, known_values)
            # Two distinct source keys can sanitise to the same output
            # key (rule 8): keep the later entry under a suffixed key
            # and record the collision instead of silently dropping it.
            final_k = safe_k
            collided = False
            if isinstance(final_k, str) and final_k in out:
                n = 2
                while f"{safe_k} ({n})" in out:
                    n += 1
                final_k = f"{safe_k} ({n})"
                collided = True
            child = f"{path}.{final_k}"
            if key_scrubbed:
                redactions.append({
                    "path": child,
                    "reason": "mapping key contained credential material; "
                              "key replaced with the redaction marker",
                })
            if path_reason is not None:
                redactions.append({"path": child, "reason": path_reason})
            if collided:
                redactions.append({
                    "path": child,
                    "reason": "mapping keys collided after sanitisation; "
                              "entry kept under a suffixed key so no "
                              "value is silently dropped",
                })
            if place == "secret" and not isinstance(v, bool):
                if v not in (None, "", [], {}):
                    redactions.append({
                        "path": child,
                        "reason": "secret by its name or place (key, env value, header, "
                                  "webhook address); value replaced with the redaction marker",
                    })
                    out[final_k] = PLACEHOLDER
                else:
                    out[final_k] = v
                continue
            if (
                isinstance(k, str)
                and k.lower() in _PATH_KEYS
                and isinstance(v, str)
            ):
                rewritten = _rewrite_path(v, child, redactions, data_dir)
                if rewritten is not None:
                    # The rewritten form can itself carry a secret (a
                    # basename that is a stored value), so it goes
                    # through the string scrub before it is stored.
                    out[final_k] = _sanitize_string(
                        rewritten, child, redactions, list(known_values)
                    )
                    continue
            out[final_k] = sanitize_for_export(
                v, child, redactions, known_values=known_values,
                data_dir=data_dir,
                _place=place,
            )
        return out
    if isinstance(value, (list, tuple)):
        return [
            sanitize_for_export(
                v, f"{path}[{i}]", redactions, known_values=known_values,
                data_dir=data_dir, _place=place,
            )
            for i, (v, place) in enumerate(zip(value, places_in_list(_place, value)))
        ]
    if isinstance(value, str):
        return _sanitize_string(value, path, redactions, list(known_values), _place)
    if _place == "secret" and value is not None and not isinstance(value, bool):
        redactions.append({"path": path, "reason": "number under a secret name"})
        return PLACEHOLDER
    return value


def serialize_export_bundle(bundle: dict) -> str:
    """Serialize *bundle*, refusing anything over MAX_EXPORT_BYTES.

    The bundle is built whole in memory; the cap turns runaway growth
    into a clear error at the route instead of an unbounded response.
    """
    raw = json.dumps(bundle)
    size = len(raw.encode("utf-8"))
    if size > MAX_EXPORT_BYTES:
        raise ExportTooLargeError(
            f"export bundle is {size} bytes, over the "
            f"{MAX_EXPORT_BYTES}-byte cap"
        )
    return raw


async def build_export_bundle(
    *,
    config,
    notifications=None,
    projects=None,
    desktop_settings=None,
    secrets=None,
    agent_registry=None,
    now: datetime | None = None,
) -> dict:
    """Assemble the export bundle from the install's live stores.

    Every store argument is optional: a missing store omits its section
    and records the omission in ``manifest.excluded`` rather than failing
    the whole export.
    """
    redactions: list[dict] = []
    omissions: list[dict] = []

    # Secret references first: the known values scrub every section below.
    secret_references: list[dict] = []
    known_values: list[str] = []
    if secrets is not None:
        for meta in await secrets.list():
            secret_references.append({
                k: meta.get(k)
                for k in ("name", "category", "description", "write_once", "agents")
            })
            record = await secrets.get(meta["name"], source="backup-export")
            if record and record.get("value"):
                known_values.append(record["value"])
        omissions.append({
            "path": "secrets",
            "reason": "secret values are never exported; names, categories "
                      "and agent grants are listed under secret_references "
                      "so an import can prompt for re-entry",
        })
    else:
        omissions.append({
            "path": "secrets",
            "reason": "secrets store unavailable on this install",
        })

    # The data dir is the config file's directory, the codebase-wide
    # convention (routes derive it from config_path the same way).
    config_path = getattr(config, "config_path", None)
    data_dir = str(Path(config_path).parent) if config_path else None

    def clean(value: Any, path: str) -> Any:
        return sanitize_for_export(
            value, path, redactions, known_values=known_values,
            data_dir=data_dir,
        )

    bundle: dict[str, Any] = {}

    # Config, with the agent lists lifted into their own section.
    config_dict = config.to_dict()
    config_agents = config_dict.pop("agents", [])
    config_archived = config_dict.pop("archived_agents", [])
    if getattr(config, "wallhaven_api_key", None):
        # A secret config field AppConfig.to_dict() already omits; record
        # the omission so the manifest is complete.
        omissions.append({
            "path": "config.wallhaven_api_key",
            "reason": "secret config field; not exported",
        })
    bundle["config"] = clean(config_dict, "config")

    # Agents: config-defined agents plus registry identities.
    agents_section: dict[str, Any] = {
        "active": clean(config_agents, "agents.active"),
        "archived": clean(config_archived, "agents.archived"),
    }
    if agent_registry is not None:
        rows = await agent_registry.list_all()
        agents_section["registry"] = clean(
            [
                {k: row.get(k) for k in _REGISTRY_FIELDS if k in row}
                for row in rows
            ],
            "agents.registry",
        )
    else:
        omissions.append({
            "path": "agents.registry",
            "reason": "agent registry unavailable on this install",
        })
    bundle["agents"] = agents_section

    # Projects, each with its membership rows.
    if projects is not None:
        project_entries = []
        for project in await projects.list_projects(status=None):
            entry = dict(project)
            entry["members"] = await projects.list_members(project["id"])
            project_entries.append(entry)
        bundle["projects"] = clean(project_entries, "projects")
    else:
        omissions.append({
            "path": "projects",
            "reason": "project store unavailable on this install",
        })

    # Notification delivery prefs + DND per user (no notification content).
    if notifications is not None:
        bundle["notification_prefs"] = clean(
            await notifications.export_prefs(), "notification_prefs"
        )
    else:
        omissions.append({
            "path": "notification_prefs",
            "reason": "notification store unavailable on this install",
        })

    # Desktop settings + namespaced preferences per user.
    if desktop_settings is not None:
        bundle["preferences"] = clean(
            await desktop_settings.export_all(), "preferences"
        )
    else:
        omissions.append({
            "path": "preferences",
            "reason": "desktop settings store unavailable on this install",
        })

    # Reference metadata is free text -- a description can quote the
    # very value it describes -- so it goes through the same scrub as
    # every other section, now that known_values is fully collected.
    bundle["secret_references"] = clean(secret_references, "secret_references")

    exported_at = (now or datetime.now(timezone.utc)).isoformat()
    manifest = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "exported_at": exported_at,
        "taos_version": __version__,
        "contains_all_users_data": True,
        "sections": [k for k in bundle],
        "excluded": omissions + redactions,
    }
    return {"manifest": manifest, **bundle}
