#!/usr/bin/env python3
"""Check that every container image in the Store catalog actually resolves.

Of the images in ``app-catalog/services/*/manifest.yaml``, a tag that no
registry serves makes Install fail for everybody with ``docker pull failed``.
This script reads every catalog image and asks its registry for the manifest,
so a broken pin is caught before it reaches users.

For each docker image reference it:

- parses ``[registry/]repo:tag`` or ``[registry/]repo@sha256:...`` into the
  registry, repository and reference (docker.io is the default registry and
  gets the ``library/`` prefix for single-name images);
- asks the registry for the manifest with HTTP HEAD, authenticating with an
  anonymous pull token (docker.io and ghcr.io both hand one out);
- retries a few times on 429 and network errors.

Classification is deliberately conservative: only a definitive 404 is
``missing``. A 429, a 5xx, a network error, or a 401 that survives a fresh
token are all ``not_checked`` -- the image is NOT reported missing on a signal
that could be a transient or an auth hiccup. LXC ``images:`` references are not
docker images and are skipped. Digest references are checked like any other.

Exit code 1 only when at least one image is really ``missing``; an all-ok or
all-not-checked run exits 0 (a flaky registry must not fail the build).

Usage:
    python scripts/check_catalog_images.py [--root app-catalog] [--concurrency N]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import yaml

# Registries that hand out anonymous pull tokens, and how to ask for one.
_TOKEN_URLS = {
    "registry-1.docker.io": "https://auth.docker.io/token",
    "docker.io": "https://auth.docker.io/token",
    "ghcr.io": "https://ghcr.io/token",
}
# Where the v2 API lives for each registry (docker.io has two equivalent hosts;
# registry-1.docker.io is the canonical one the token service issues for).
_API_HOSTS = {
    "docker.io": "registry-1.docker.io",
    "registry-1.docker.io": "registry-1.docker.io",
    "ghcr.io": "ghcr.io",
    "quay.io": "quay.io",
}
_MANIFEST_ACCEPT = ", ".join(
    [
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.oci.image.index.v1+json",
    ]
)

OK = "ok"
MISSING = "missing"
NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class ImageRef:
    """One docker image reference found in a manifest, with its app id."""

    app_id: str
    image: str
    registry: str
    repo: str
    reference: str


@dataclass(frozen=True)
class Result:
    app_id: str
    image: str
    status: str
    detail: str = ""


# --- catalog walk -----------------------------------------------------------


def _iter_service_manifests(services_root: Path):
    for manifest in sorted(services_root.glob("*/manifest.yaml")):
        try:
            data = yaml.safe_load(manifest.read_text())
        except (yaml.YAMLError, OSError):
            continue
        if isinstance(data, dict):
            yield manifest.parent.name, data


def _is_docker_image(image: str) -> bool:
    """An LXC base reference (``images:debian/bookworm``) is not a docker
    registry image and must never be sent to a registry."""
    return not str(image).startswith("images:")


def collect_images(services_root: Path) -> list[ImageRef]:
    """Every docker image reference in the catalog, one ImageRef per image.

    Reads each service manifest's ``install.image`` and any
    ``install.components[].image`` (a service that ships sidecar containers).
    """
    refs: list[ImageRef] = []
    for app_id, data in _iter_service_manifests(services_root):
        install = data.get("install") or {}
        candidates = []
        if isinstance(install.get("image"), str):
            candidates.append(install["image"])
        for comp in install.get("components") or []:
            if isinstance(comp, dict) and isinstance(comp.get("image"), str):
                candidates.append(comp["image"])
        for image in candidates:
            if not _is_docker_image(image):
                continue
            parsed = parse_reference(image)
            refs.append(
                ImageRef(
                    app_id=app_id,
                    image=image,
                    registry=parsed.registry,
                    repo=parsed.repo,
                    reference=parsed.reference,
                )
            )
    return refs


# --- registry reference parsing ---------------------------------------------


@dataclass(frozen=True)
class ParsedRef:
    registry: str
    repo: str
    reference: str


def parse_reference(image: str) -> ParsedRef:
    """Split ``[registry/]repo[:tag|@digest]`` into its parts.

    The first path segment is the registry only when it names a registry host
    (contains a dot or ``localhost``) or is a known registry; otherwise the
    whole thing is a docker.io repository. A single-name image on docker.io
    gets the ``library/`` prefix.
    """
    ref = image.strip()
    registry = "registry-1.docker.io"
    # Split off a digest (@sha256:...) or a tag (:tag), registry/path intact.
    if "@" in ref:
        repo_part, reference = ref.split("@", 1)
    elif ":" in ref.rsplit("/", 1)[-1]:
        repo_part, reference = ref.rsplit(":", 1)
    else:
        repo_part, reference = ref, "latest"

    segments = repo_part.split("/")
    if len(segments) > 1 and _looks_like_registry(segments[0]):
        registry = segments[0]
        repo = "/".join(segments[1:])
    else:
        repo = repo_part
        if registry == "registry-1.docker.io" and "/" not in repo:
            repo = f"library/{repo}"
    return ParsedRef(registry=registry, repo=repo, reference=reference)


def _looks_like_registry(segment: str) -> bool:
    return "." in segment or ":" in segment or segment == "localhost"


# --- HTTP (real transport) --------------------------------------------------


def _http_head(url: str, headers: dict, timeout: float = 15) -> int:
    req = urllib.request.Request(url, headers=headers, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return -1  # network error / timeout: treated as not_checked


def _fetch_token(registry: str, repo: str) -> str:
    base = _TOKEN_URLS.get(registry)
    if not base:
        return ""
    scope = f"repository:{repo}:pull"
    service = "registry.docker.io" if "docker.io" in registry else registry
    url = f"{base}?service={urllib.parse.quote(service)}&scope={urllib.parse.quote(scope)}"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            return json.loads(resp.read()).get("token", "")
    except Exception:
        return ""


def _api_base(registry: str) -> str:
    host = _API_HOSTS.get(registry, registry)
    scheme = "https"
    return f"{scheme}://{host}/v2"


def real_status_fn(registry: str, repo: str, reference: str) -> int:
    """One manifest HEAD against the live registry, with one token retry.

    Returns the HTTP status, or -1 for a network error. A 401 is retried once
    with a freshly fetched token (the anonymous token may have expired).
    """
    token = _fetch_token(registry, repo)
    url = f"{_api_base(registry)}/{repo}/manifests/{reference}"
    headers = {"Accept": _MANIFEST_ACCEPT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status = _http_head(url, headers)
    if status == 401:
        token = _fetch_token(registry, repo)
        headers = {"Accept": _MANIFEST_ACCEPT}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        status = _http_head(url, headers)
    return status


# --- classification (the decision the tests pin) ----------------------------


def classify_reference(
    registry: str,
    repo: str,
    reference: str,
    *,
    status_fn,
    token_fn,
    retries: int = 3,
    backoff: float = 1.0,
) -> str:
    """Decide ok / missing / not_checked for one image reference.

    ``status_fn(registry, repo, reference) -> int`` returns an HTTP status (or
    raises for a network error); ``token_fn(registry, repo) -> str`` returns an
    anonymous pull token. Only a definitive 404 is ``missing``; a 429, a 5xx, a
    network error, or a 401 that persists after a fresh token are
    ``not_checked``. A 401 is retried once with a fresh token before deciding.
    """
    for attempt in range(retries):
        try:
            status = status_fn(registry, repo, reference)
        except Exception:
            status = -1
        if status == 200:
            return OK
        if status == 404:
            return MISSING
        if status == 401:
            # One retry with a freshly fetched token; if it still 401s the repo
            # is private or gone, which is not a definitive "missing".
            try:
                token_fn(registry, repo)
            except Exception:
                pass
            try:
                status = status_fn(registry, repo, reference)
            except Exception:
                status = -1
            if status == 200:
                return OK
            if status == 404:
                return MISSING
            return NOT_CHECKED
        if status == 429 or status == -1 or status >= 500:
            # Transient: retry, then give up as not_checked (never missing).
            if attempt < retries - 1:
                time.sleep(backoff * (attempt + 1))
                continue
            return NOT_CHECKED
        # Any other status (400, 403, ...) is not a clean signal either.
        return NOT_CHECKED
    return NOT_CHECKED


# --- summary / exit code ----------------------------------------------------


def exit_code_for(results: list[dict]) -> int:
    """1 only when at least one image is really missing; else 0."""
    return 1 if any(r.get("status") == MISSING for r in results) else 0


def check(root: Path, *, status_fn=real_status_fn, token_fn=_fetch_token) -> list[Result]:
    services_root = root / "app-catalog" / "services"
    refs = collect_images(services_root)
    results: list[Result] = []
    for ref in refs:
        status = classify_reference(ref.registry, ref.repo, ref.reference,
                                    status_fn=status_fn, token_fn=token_fn)
        results.append(Result(app_id=ref.app_id, image=ref.image, status=status))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "check catalog images").splitlines()[0])
    parser.add_argument("--root", default=".", help="repo root (contains app-catalog/)")
    parser.add_argument("--json", action="store_true", help="emit JSON results")
    args = parser.parse_args(argv)

    root = Path(args.root)
    results = check(root)
    as_dicts = [{"app_id": r.app_id, "image": r.image, "status": r.status} for r in results]

    if args.json:
        print(json.dumps(as_dicts, indent=1))
    else:
        for r in results:
            print(f"{r.status:12} {r.app_id:28} {r.image}")
        counts: dict[str, int] = {}
        for r in results:
            counts[r.status] = counts.get(r.status, 0) + 1
        print("\nsummary:", counts, file=sys.stderr)

    return exit_code_for(as_dicts)


if __name__ == "__main__":
    raise SystemExit(main())