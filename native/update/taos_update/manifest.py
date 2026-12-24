# SPDX-License-Identifier: AGPL-3.0-or-later
"""The attested update manifest (native/ci/update_manifest.py writes it). Strict: anything odd is refused."""
import json
import re

COMMIT = re.compile(r"[0-9a-f]{40}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+~-]*")
_SHA = re.compile(r"[0-9a-f]{64}")


class BadManifest(ValueError):
    pass


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise BadManifest(f"the update manifest is not valid: {what}")


def _str(value, pattern) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _file(entry, what: str) -> None:
    _need(isinstance(entry, dict) and _str(entry.get("name"), _NAME) and _str(entry.get("sha256"), _SHA), what)


def parse(data: bytes) -> dict:
    try:
        m = json.loads(data)
    except ValueError as exc:
        raise BadManifest("the update manifest is not JSON") from exc
    _need(isinstance(m, dict) and m.get("scheme") == "taos-update-manifest" and m.get("version") == 1, "scheme")
    _need(_str(m.get("commit"), COMMIT), "commit")
    _need(type(m.get("build")) is int and m["build"] > 0, "build number")
    _need(_str(m.get("release"), _NAME), "release")
    _file(m.get("bundle"), "bundle")
    if m.get("session_deb") is not None:
        _file(m["session_deb"], "session package")
        _need(_str(m["session_deb"].get("version"), _NAME), "session package version")
    _need(isinstance(m.get("qt"), str) and isinstance(m.get("changes"), list), "details")
    m["changes"] = [{"id": str(c.get("id", "")), "title": str(c.get("title", "")), "text": str(c.get("text", ""))}
                    for c in m["changes"][:30] if isinstance(c, dict)]
    return m
