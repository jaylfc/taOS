"""tsk-r4jd2u: scripts/check_catalog_images.py verifies every catalog image
resolves against its registry before Install can fail for everybody.

The script reads every app-catalog/services/*/manifest.yaml, extracts the
docker install image(s), and asks the registry for the manifest (HEAD with an
anonymous token, a few at a time, retrying on 429 and network errors). A 404 is
"missing"; a 429 / network / 5xx answer is "not checked", never "missing"; an
LXC-style ``images:`` reference is skipped; digest references are accepted. Exit
code 1 only for images that are really missing.

These tests drive the pure decision logic (classify / parse) and the catalog
walk against a fake registry, with NO network: every HTTP case is simulated by
a stub transport.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check_catalog_images.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("check_catalog_images", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_catalog_images"] = mod
    spec.loader.exec_module(mod)
    return mod


# --- catalog walk -----------------------------------------------------------

def test_walk_finds_docker_images(tmp_path):
    """The walk collects the image of every docker-method service manifest and
    skips non-docker installs and LXC ``images:`` references."""
    mod = _load_script()
    svc = tmp_path / "app-catalog" / "services"
    (svc / "alpha").mkdir(parents=True)
    (svc / "alpha" / "manifest.yaml").write_text(
        "id: alpha\ninstall:\n  image: louislam/uptime-kuma:1.23\n  method: docker\n"
    )
    (svc / "beta").mkdir(parents=True)
    (svc / "beta" / "manifest.yaml").write_text(
        "id: beta\ninstall:\n  image: images:debian/bookworm\n  method: lxc\n"
    )
    (svc / "gamma").mkdir(parents=True)
    (svc / "gamma" / "manifest.yaml").write_text(
        "id: gamma\ninstall:\n  image: nginx:latest\n  method: docker\n"
        "  components:\n    - name: db\n      image: postgres:16-alpine\n"
    )
    found = mod.collect_images(svc)
    refs = sorted(r.image for r in found)
    # alpha + gamma's two docker images; beta's lxc images: reference skipped.
    assert refs == ["louislam/uptime-kuma:1.23", "nginx:latest", "postgres:16-alpine"]
    assert all(r.app_id == ("gamma" if "postgres" in r.image else r.app_id) for r in found)


def test_walk_skips_lxc_images_reference(tmp_path):
    """An ``images:`` reference (LXC base) is never a docker registry image."""
    mod = _load_script()
    svc = tmp_path / "app-catalog" / "services"
    (svc / "gitea-lxc").mkdir(parents=True)
    (svc / "gitea-lxc" / "manifest.yaml").write_text(
        "id: gitea-lxc\ninstall:\n  image: images:debian/bookworm\n  method: lxc\n"
    )
    assert mod.collect_images(svc) == []


# --- registry reference parsing --------------------------------------------

@pytest.mark.parametrize(
    "image,registry,repo,reference",
    [
        ("nginx:latest", "registry-1.docker.io", "library/nginx", "latest"),
        ("louislam/uptime-kuma:1.23", "registry-1.docker.io", "louislam/uptime-kuma", "1.23"),
        ("ghcr.io/linkwarden/linkwarden:v2.13.0", "ghcr.io", "linkwarden/linkwarden", "v2.13.0"),
        ("ghcr.io/janhq/jan-server:0.5.14", "ghcr.io", "janhq/jan-server", "0.5.14"),
        ("quay.io/prometheus/prometheus:v2.50.0", "quay.io", "prometheus/prometheus", "v2.50.0"),
        ("excalidraw/excalidraw@sha256:abc123", "registry-1.docker.io", "excalidraw/excalidraw", "sha256:abc123"),
    ],
)
def test_parse_reference(image, registry, repo, reference):
    mod = _load_script()
    ref = mod.parse_reference(image)
    assert (ref.registry, ref.repo, ref.reference) == (registry, repo, reference)


# --- classification against a fake registry --------------------------------

class FakeRegistry:
    """A stub transport: maps (registry, repo, reference) -> HTTP status."""

    def __init__(self, outcomes: dict):
        self.outcomes = outcomes
        self.calls: list = []

    def status(self, registry: str, repo: str, reference: str) -> int:
        self.calls.append((registry, repo, reference))
        return self.outcomes.get((registry, repo, reference), 404)


def _classify(mod, fake, registry, repo, reference):
    return mod.classify_reference(
        registry, repo, reference, status_fn=fake.status,
        token_fn=lambda r, rp: "tok",
    )


def test_exists_is_ok():
    mod = _load_script()
    fake = FakeRegistry({("registry-1.docker.io", "nginx", "latest"): 200})
    assert _classify(mod, fake, "registry-1.docker.io", "nginx", "latest") == "ok"


def test_404_is_missing():
    mod = _load_script()
    fake = FakeRegistry({("registry-1.docker.io", "nginx", "latest"): 404})
    assert _classify(mod, fake, "registry-1.docker.io", "nginx", "latest") == "missing"


def test_401_with_token_is_retried_then_resolved():
    """A 401 on the manifest fetch means the anonymous token is missing or
    expired: the script fetches a token and retries, and a 200 after that is
    'ok', not 'missing'."""
    mod = _load_script()
    seen = {"n": 0}

    def status(registry, repo, reference):
        seen["n"] += 1
        # first attempt 401 (no/expired token), retry with token 200
        return 401 if seen["n"] == 1 else 200

    result = mod.classify_reference(
        "registry-1.docker.io", "nginx", "latest",
        status_fn=status, token_fn=lambda r, rp: "tok",
    )
    assert result == "ok"
    assert seen["n"] == 2


def test_401_without_token_is_not_checked():
    """A 401 that persists after fetching a token (private / gone repo) is a
    'not checked' signal, never a definitive 'missing'."""
    mod = _load_script()

    def status(registry, repo, reference):
        return 401

    result = mod.classify_reference(
        "ghcr.io", "janhq/jan-server", "0.5.14",
        status_fn=status, token_fn=lambda r, rp: "tok",
    )
    assert result == "not_checked"


def test_429_is_not_checked():
    mod = _load_script()
    fake = FakeRegistry({("registry-1.docker.io", "nginx", "latest"): 429})
    assert _classify(mod, fake, "registry-1.docker.io", "nginx", "latest") == "not_checked"


def test_network_error_is_not_checked():
    mod = _load_script()

    def status(registry, repo, reference):
        raise OSError("connection reset")

    result = mod.classify_reference(
        "registry-1.docker.io", "nginx", "latest",
        status_fn=status, token_fn=lambda r, rp: "tok",
    )
    assert result == "not_checked"


def test_digest_reference_is_accepted():
    mod = _load_script()
    fake = FakeRegistry({("registry-1.docker.io", "excalidraw/excalidraw", "sha256:abc"): 200})
    assert _classify(mod, fake, "registry-1.docker.io", "excalidraw/excalidraw", "sha256:abc") == "ok"


# --- exit-code policy -------------------------------------------------------

def test_exit_code_is_1_only_for_missing():
    """The summary exits 1 only when at least one image is 'missing'; a run
    that is all 'ok' or all 'not_checked' exits 0."""
    mod = _load_script()
    assert mod.exit_code_for([{"status": "ok"}, {"status": "not_checked"}]) == 0
    assert mod.exit_code_for([{"status": "not_checked"}]) == 0
    assert mod.exit_code_for([{"status": "ok"}, {"status": "missing"}]) == 1
    assert mod.exit_code_for([]) == 0