"""tsk-r4jd2u round 2: check_catalog_images.py must also compare the manifest
port with the image's ExposedPorts, so a port the image does not expose is a
finding WITHOUT docker ("That catches 4 of these without docker", msg 17651).

A download that works is not an app that opens: filebrowser, excalidraw and
farfalle all pin a tag that resolves but declare a container port the image
does not EXPOSE, so the published port forwards to nothing. The checker reads
the image CONFIG blob (manifest -> config digest -> config JSON ->
config.container_config.ExposedPorts) and reports a declared-but-not-exposed
port as ``port_mismatch``. An image that exposes nothing is ``not_checked``
(no signal), never a mismatch.

These tests drive the pure decision logic against a fake registry config, with
NO network.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check_catalog_images.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("check_catalog_images", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["check_catalog_images"] = mod
    spec.loader.exec_module(mod)
    return mod


# --- the port comparison decision (the thing the tests pin) ----------------


def test_declared_port_not_exposed_is_a_finding():
    """A manifest port the image does not EXPOSE is port_mismatch, not ok.
    filebrowser: manifest 8080, image EXPOSE 80."""
    mod = _load_script()
    verdict = mod.compare_ports(
        declared=[8080],
        exposed=[80],
    )
    assert verdict == "port_mismatch"


def test_declared_port_exposed_is_ok():
    """A manifest port the image does EXPOSE is ok."""
    mod = _load_script()
    assert mod.compare_ports(declared=[80], exposed=[80]) == "ok"


def test_image_exposes_nothing_is_not_checked():
    """An image that exposes no port gives no signal: not_checked, never a
    mismatch (the lead: 'an image that exposes nothing = not checked')."""
    mod = _load_script()
    assert mod.compare_ports(declared=[3001], exposed=[]) == "not_checked"
    assert mod.compare_ports(declared=[3001], exposed=None) == "not_checked"


def test_no_declared_ports_is_not_checked():
    """A manifest that declares no container port has nothing to compare."""
    mod = _load_script()
    assert mod.compare_ports(declared=[], exposed=[80]) == "not_checked"
    assert mod.compare_ports(declared=None, exposed=[80]) == "not_checked"


def test_partial_exposure_is_a_finding():
    """farfalle: manifest declares one port, image exposes three; a declared
    port outside the exposed set is still a mismatch."""
    mod = _load_script()
    # declared 3002, image exposes 3000/8000/8080 -> 3002 not exposed
    assert mod.compare_ports(declared=[3002], exposed=[3000, 8000, 8080]) == "port_mismatch"
    # declared 3000 (the page port), image exposes it -> ok
    assert mod.compare_ports(declared=[3000], exposed=[3000, 8000, 8080]) == "ok"


def test_multiple_declared_ports_all_must_be_exposed():
    """whisper declares 9000 and 9001; if the image exposed only 9000, that is
    a mismatch (every declared port must be exposed)."""
    mod = _load_script()
    assert mod.compare_ports(declared=[9000, 9001], exposed=[9000]) == "port_mismatch"
    assert mod.compare_ports(declared=[9000, 9001], exposed=[9000, 9001]) == "ok"


def test_host_container_string_form_compared_on_container_side():
    """install.ports may be "host:container" strings; the comparison is on the
    CONTAINER side (what the image must expose), not the host side."""
    mod = _load_script()
    # "30000:80" -> container 80; image exposes 80 -> ok
    assert mod.compare_ports(declared=["30000:80"], exposed=[80]) == "ok"
    # "30000:8080" -> container 8080; image exposes 80 -> mismatch
    assert mod.compare_ports(declared=["30000:8080"], exposed=[80]) == "port_mismatch"


# --- ExposedPorts extraction from a config blob -----------------------------


def test_exposed_ports_parsed_from_config_blob():
    """The config blob's container_config.ExposedPorts maps "80/tcp" -> None;
    the extractor returns the numeric ports."""
    mod = _load_script()
    config = {"config": {"ExposedPorts": {"80/tcp": None, "443/tcp": None}}}
    assert sorted(mod.exposed_ports_from_config(config)) == [80, 443]


def test_exposed_ports_empty_and_missing():
    mod = _load_script()
    assert mod.exposed_ports_from_config({"config": {"ExposedPorts": {}}}) == []
    assert mod.exposed_ports_from_config({"config": {}}) == []
    assert mod.exposed_ports_from_config({}) == []
    # a malformed entry does not crash the extractor
    assert mod.exposed_ports_from_config({"config": {"ExposedPorts": {"http": None}}}) == []


# --- exit-code policy with port findings ------------------------------------


def test_port_mismatch_exits_nonzero():
    """A port_mismatch is a real finding: the summary must exit non-zero so the
    daily workflow catches it (same class as 'missing')."""
    mod = _load_script()
    assert mod.exit_code_for([{"status": "port_mismatch"}]) == 1
    # a not_checked port finding alone must NOT fail the build (no signal)
    assert mod.exit_code_for([{"status": "not_checked"}]) == 0
    # ok + missing still behaves as before
    assert mod.exit_code_for([{"status": "ok"}, {"status": "port_mismatch"}]) == 1


# --- the registry config fetch (fake transport, no network) ----------------


class FakeConfigRegistry:
    """Stub that serves manifest -> config digest -> config JSON."""

    def __init__(self, manifest_digest: str, config: dict):
        self.manifest_digest = manifest_digest
        self.config = config
        self.manifest_calls = 0
        self.config_calls = 0

    def manifest(self, registry, repo, reference):
        """Return (status, headers, body-bytes) for a manifest GET."""
        self.manifest_calls += 1
        import json

        body = json.dumps({"config": {"digest": self.manifest_digest}}).encode()
        return 200, {"Content-Type": "application/vnd.docker.distribution.manifest.v2+json"}, body

    def config_blob(self, registry, repo, digest):
        import json

        self.config_calls += 1
        return 200, json.dumps(self.config).encode()


def test_check_reports_port_mismatch_for_real_manifest():
    """End-to-end on a fake registry: a manifest whose image exposes 80 while
    the manifest declares 8080 is reported port_mismatch."""
    mod = _load_script()
    fake = FakeConfigRegistry("sha256:deadbeef", {"config": {"ExposedPorts": {"80/tcp": None}}})
    results = mod.check_ports(
        declared_by_app={"filebrowser": [8080]},
        image_by_app={"filebrowser": "filebrowser/filebrowser:v2.63.23"},
        manifest_fn=fake.manifest,
        config_fn=fake.config_blob,
        token_fn=lambda r, rp: "tok",
    )
    assert results["filebrowser"]["status"] == "port_mismatch"
    assert results["filebrowser"]["exposed"] == [80]


def test_check_reports_ok_when_port_exposed():
    mod = _load_script()
    fake = FakeConfigRegistry("sha256:cafe", {"config": {"ExposedPorts": {"80/tcp": None}}})
    results = mod.check_ports(
        declared_by_app={"excalidraw": [80]},
        image_by_app={"excalidraw": "excalidraw/excalidraw:latest"},
        manifest_fn=fake.manifest,
        config_fn=fake.config_blob,
        token_fn=lambda r, rp: "tok",
    )
    assert results["excalidraw"]["status"] == "ok"


def test_check_reports_not_checked_when_image_exposes_nothing():
    mod = _load_script()
    fake = FakeConfigRegistry("sha256:beef", {"config": {}})
    results = mod.check_ports(
        declared_by_app={"anything-llm": [3001]},
        image_by_app={"anything-llm": "mintplexlabs/anythingllm:1.21.0"},
        manifest_fn=fake.manifest,
        config_fn=fake.config_blob,
        token_fn=lambda r, rp: "tok",
    )
    assert results["anything-llm"]["status"] == "not_checked"


def test_check_reports_not_checked_when_config_unreachable():
    """A config blob that cannot be fetched (404/401/network) is not_checked,
    never a mismatch: the conservative rule from round 1 holds."""
    mod = _load_script()

    def manifest_fn(registry, repo, reference):
        import json

        return 200, {}, json.dumps({"config": {"digest": "sha256:nope"}}).encode()

    def config_fn(registry, repo, digest):
        return 404, b""

    results = mod.check_ports(
        declared_by_app={"uptime-kuma": [3001]},
        image_by_app={"uptime-kuma": "louislam/uptime-kuma:1.23.15"},
        manifest_fn=manifest_fn,
        config_fn=config_fn,
        token_fn=lambda r, rp: "tok",
    )
    assert results["uptime-kuma"]["status"] == "not_checked"

def test_the_image_of_a_companion_is_checked_too():
    """The real catalog: the databases next to linkwarden and librechat."""
    root = Path(__file__).resolve().parents[2] / "app-catalog" / "services"
    images = {(r.app_id, r.repo) for r in .collect_images(root)}
    assert {("linkwarden", "library/postgres"), ("librechat", "library/mongo")} <= images
