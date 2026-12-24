# SPDX-License-Identifier: AGPL-3.0-or-later
"""What is the newest version, and is it ours? Read only; the answer is never "up to date" unless it is known."""
from . import fetch, manifest, status, verify
from .config import Config, UpdateError


def newest(cfg: Config):
    """(manifest dict, verified). Raises UpdateError when there is nothing that can be trusted."""
    data = fetch.small(f"{cfg.base_url}/update-manifest.json")
    try:
        attestation = fetch.small(f"{cfg.base_url}/update-manifest.sigstore.json")
    except fetch.Missing as exc:
        raise verify.Unverified("The newest version has no taOS signature, so it will not be installed.") from exc
    verify.verify(cfg, data, attestation)
    return manifest.parse(data)


def _answer(state, message="", offer=None):
    return {"state": state, "message": message, "offer": offer}


def check(cfg: Config) -> dict:
    try:
        m = newest(cfg)
    except fetch.Offline as exc:
        return _answer("offline", str(exc))
    except fetch.Missing:
        return _answer("unverified", "No signed version has been published yet.")
    except verify.Unverified as exc:
        return _answer("unverified", str(exc))
    except (UpdateError, manifest.BadManifest) as exc:
        return _answer("error", str(exc))
    current = status.read_installed(cfg).get("current")
    if current and m["build"] <= current["build"]:
        return _answer("up-to-date")
    seen = set(current.get("changes", [])) if current else set()
    offer = {"commit": m["commit"], "build": m["build"], "verified": True, "size": m["bundle"].get("size"),
             "changes": [{"title": c["title"], "text": c["text"]} for c in m["changes"] if c["id"] not in seen]}
    return _answer("available", "", offer)
