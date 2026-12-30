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
PORT_MISMATCH = "port_mismatch"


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


# --- port vs ExposedPorts (tsk-r4jd2u round 2) ------------------------------


def _container_side(port) -> int | None:
    """The container-side port number of one ``install.ports`` entry.

    ``install.ports`` is either a bare container port (``8080``) or a
    ``"host:container"`` string (``"30000:80"``). The image must expose the
    CONTAINER side, so that is what we compare; ``None`` when the entry carries
    no usable number.
    """
    text = str(port).strip()
    if ":" in text:
        text = text.rsplit(":", 1)[1]
    try:
        return int(text)
    except ValueError:
        return None


def compare_ports(*, declared, exposed) -> str:
    """Decide ok / port_mismatch / not_checked for one app's ports.

    ``declared`` is the manifest's ``install.ports`` (bare ports or
    ``"host:container"`` strings); ``exposed`` is the numeric set of ports the
    image config EXPOSEs, or ``None``/empty when the image exposes nothing or
    the config could not be read.

    A declared port the image does not EXPOSE is ``port_mismatch`` (the
    published port forwards to nothing: "a download that works is not an app
    that opens"). An image that exposes nothing, or a manifest that declares no
    port, gives no signal: ``not_checked``, never a mismatch.
    """
    declared_ports = {p for p in (_container_side(x) for x in (declared or [])) if p is not None}
    if not declared_ports:
        return NOT_CHECKED
    exposed_set = {int(p) for p in (exposed or [])}
    if not exposed_set:
        return NOT_CHECKED
    if declared_ports <= exposed_set:
        return OK
    return PORT_MISMATCH


def exposed_ports_from_config(config: dict) -> list[int]:
    """Numeric ports from a docker image config blob's ExposedPorts.

    ``config.container_config.ExposedPorts`` maps ``"80/tcp"`` -> ``None`` (or
    an empty dict); a malformed entry (no leading number) is skipped, not fatal.
    """
    raw = {}
    if isinstance(config, dict):
        container_config = config.get("config") or config.get("container_config") or {}
        if isinstance(container_config, dict):
            raw = container_config.get("ExposedPorts") or {}
    ports = []
    for key in raw:
        num = str(key).split("/", 1)[0]
        try:
            ports.append(int(num))
        except ValueError:
            continue
    return ports


def _http_get(url: str, headers: dict, timeout: float = 15):
    """GET *url*; returns (status, response_headers, body_bytes).

    ``(-1, {}, b"")`` for a network error. Used for the manifest and config
    blob fetches, which need the body (a HEAD cannot carry it).
    """
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:
            body = b""
        return exc.code, dict(exc.headers or {}), body
    except Exception:
        return -1, {}, b""


def real_manifest_fn(registry: str, repo: str, reference: str, token_fn=_fetch_token):
    """Fetch the image manifest; returns (status, headers, body_bytes).

    Retries once on 401 with a fresh token (the anonymous token may have
    expired), mirroring ``real_status_fn``.
    """
    token = token_fn(registry, repo)
    url = f"{_api_base(registry)}/{repo}/manifests/{reference}"
    headers = {"Accept": _MANIFEST_ACCEPT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status, resp_headers, body = _http_get(url, headers)
    if status == 401:
        token = token_fn(registry, repo)
        headers = {"Accept": _MANIFEST_ACCEPT}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        status, resp_headers, body = _http_get(url, headers)
    return status, resp_headers, body


def real_config_fn(registry: str, repo: str, digest: str, token_fn=_fetch_token):
    """Fetch the image config blob by digest; returns (status, body_bytes).

    The config is not content-negotiated the way the manifest is, but sending
    the OCI/docker config media types keeps strict registries happy.
    """
    token = token_fn(registry, repo)
    url = f"{_api_base(registry)}/{repo}/blobs/{digest}"
    headers = {
        "Accept": ", ".join(
            [
                "application/vnd.docker.container.image.v1+json",
                "application/vnd.oci.image.config.v1+json",
                "*/*",
            ]
        )
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status, _resp_headers, body = _http_get(url, headers)
    return status, body


def _child_manifest_digest(manifest_json) -> str:
    """The child digest of a multi-architecture manifest LIST, or "".

    Official docker.io images (and most ghcr.io ones) are published as a
    manifest list: the top level has no ``config`` key, only ``manifests``.
    The config blob lives behind ONE child image manifest, so a port check has
    to resolve a child first. Prefer ``linux/amd64`` (the reference platform);
    fall back to the first child; "" when the document is not a list or has no
    usable child.
    """
    if not isinstance(manifest_json, dict):
        return ""
    children = manifest_json.get("manifests")
    if not isinstance(children, list) or not children:
        return ""
    for child in children:
        if not isinstance(child, dict):
            continue
        platform = child.get("platform") or {}
        if platform.get("os") == "linux" and platform.get("architecture") == "amd64":
            digest = child.get("digest", "")
            if digest:
                return digest
    for child in children:
        if isinstance(child, dict) and child.get("digest"):
            return child["digest"]
    return ""


def check_ports(
    *,
    declared_by_app: dict,
    image_by_app: dict,
    manifest_fn,
    config_fn,
    token_fn,
) -> dict:
    """Per-app port verdict: manifest ``install.ports`` vs image ExposedPorts.

    ``declared_by_app`` maps app_id -> ``install.ports``; ``image_by_app`` maps
    app_id -> the primary docker image reference. For each app the manifest is
    fetched (to learn the config digest), then the config blob (to learn the
    exposed ports), then ``compare_ports`` decides. Any fetch failure is
    ``not_checked`` (conservative: a flaky registry must not invent a finding).
    """
    out: dict = {}
    for app_id in sorted(declared_by_app):
        declared = declared_by_app[app_id]
        image = image_by_app.get(app_id)
        if not image or not _is_docker_image(image):
            out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": "not a docker image"}
            continue
        parsed = parse_reference(image)
        status, _headers, body = manifest_fn(parsed.registry, parsed.repo, parsed.reference)
        if status != 200:
            out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": f"manifest {status}"}
            continue
        try:
            manifest_json = json.loads(body)
        except ValueError:
            out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": "manifest not JSON"}
            continue
        # A single image manifest carries ``config``; a multi-arch manifest list
        # does not, so resolve a child (linux/amd64 preferred) and fetch its
        # manifest to learn the config digest.
        digest = manifest_json.get("config", {}).get("digest", "") if isinstance(manifest_json, dict) else ""
        if not digest:
            child = _child_manifest_digest(manifest_json)
            if not child:
                out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": "no config digest"}
                continue
            status, _headers, body = manifest_fn(parsed.registry, parsed.repo, child)
            if status != 200:
                out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": f"child manifest {status}"}
                continue
            try:
                digest = json.loads(body).get("config", {}).get("digest", "")
            except (ValueError, AttributeError):
                digest = ""
        if not digest:
            out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": "no config digest"}
            continue
        cstatus, cbody = config_fn(parsed.registry, parsed.repo, digest)
        if cstatus != 200:
            out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": f"config {cstatus}"}
            continue
        try:
            config = json.loads(cbody)
        except ValueError:
            out[app_id] = {"status": NOT_CHECKED, "exposed": [], "detail": "config not JSON"}
            continue
        exposed = exposed_ports_from_config(config)
        verdict = compare_ports(declared=declared, exposed=exposed)
        out[app_id] = {"status": verdict, "exposed": exposed, "declared": declared}
    return out


def collect_declared_ports(services_root: Path) -> tuple[dict, dict]:
    """app_id -> install.ports, and app_id -> primary docker image, for the
    port check. Services without a docker image or without declared ports are
    omitted (the check has nothing to say about them)."""
    declared_by_app: dict = {}
    image_by_app: dict = {}
    for app_id, data in _iter_service_manifests(services_root):
        install = data.get("install") or {}
        image = install.get("image")
        if not isinstance(image, str) or not _is_docker_image(image):
            continue
        image_by_app[app_id] = image
        ports = install.get("ports")
        if ports:
            declared_by_app[app_id] = ports
    return declared_by_app, image_by_app


# --- summary / exit code ----------------------------------------------------


def exit_code_for(results: list[dict]) -> int:
    """1 only when at least one image is really missing OR has a port the
    image does not expose; else 0. A not_checked (no signal) never fails."""
    return 1 if any(
        r.get("status") in (MISSING, PORT_MISMATCH) for r in results
    ) else 0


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
    parser.add_argument(
        "--ports",
        action="store_true",
        help="also compare each manifest port with the image ExposedPorts "
        "(a declared port the image does not expose is a finding)",
    )
    args = parser.parse_args(argv)

    root = Path(args.root)
    results = check(root)
    as_dicts = [{"app_id": r.app_id, "image": r.image, "status": r.status} for r in results]

    port_findings: dict = {}
    if args.ports:
        services_root = root / "app-catalog" / "services"
        declared_by_app, image_by_app = collect_declared_ports(services_root)
        port_findings = check_ports(
            declared_by_app=declared_by_app,
            image_by_app=image_by_app,
            manifest_fn=real_manifest_fn,
            config_fn=real_config_fn,
            token_fn=_fetch_token,
        )
        for app_id, info in port_findings.items():
            as_dicts.append({
                "app_id": app_id,
                "image": image_by_app.get(app_id, ""),
                "status": info["status"],
                "exposed": info.get("exposed", []),
                "declared": info.get("declared"),
            })

    if args.json:
        print(json.dumps(as_dicts, indent=1))
    else:
        for r in results:
            print(f"{r.status:12} {r.app_id:28} {r.image}")
        if args.ports:
            print("\nport vs ExposedPorts:", file=sys.stderr)
            for app_id, info in sorted(port_findings.items()):
                if info["status"] != OK:
                    print(
                        f"  {info['status']:12} {app_id:28} "
                        f"declared={info.get('declared')} exposed={info.get('exposed')}",
                        file=sys.stderr,
                    )
        counts: dict[str, int] = {}
        for r in results:
            counts[r.status] = counts.get(r.status, 0) + 1
        if args.ports:
            for info in port_findings.values():
                counts[info["status"]] = counts.get(info["status"], 0) + 1
        print("\nsummary:", counts, file=sys.stderr)

    return exit_code_for(as_dicts)


if __name__ == "__main__":
    raise SystemExit(main())