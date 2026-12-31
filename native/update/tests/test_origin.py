import ast
import base64
import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from conftest import sha
from taos_update import verify
from taos_update.config import Config, DESKTOP, Origin


def _attestation(manifest: bytes) -> bytes:
    statement = {
        "predicateType": "https://slsa.dev/provenance/v1",
        "subject": [{"digest": {"sha256": sha(manifest)}}],
    }
    return json.dumps(
        {"dsseEnvelope": {"payload": base64.b64encode(json.dumps(statement).encode()).decode()}}
    ).encode()


def test_desktop_command_is_the_full_list(tmp_path):
    cfg = Config()
    got = verify.command(cfg, Path("/tmp/bundle"), Path("/tmp/subject"))
    assert got == [
        "/usr/bin/cosign",
        "verify-blob-attestation",
        "--new-bundle-format",
        "--bundle",
        "/tmp/bundle",
        "--trusted-root",
        "/usr/lib/taos/update/trusted_root.json",
        "--certificate-identity",
        "https://github.com/jaylfc/taOS/.github/workflows/native.yml@refs/heads/native",
        "--certificate-oidc-issuer",
        "https://token.actions.githubusercontent.com",
        "--certificate-github-workflow-repository",
        "jaylfc/taOS",
        "--certificate-github-workflow-ref",
        "refs/heads/native",
        "--certificate-github-workflow-trigger",
        "push",
        "--type",
        "slsaprovenance1",
        "/tmp/subject",
    ]


def test_desktop_rolling_and_release_url():
    cfg = Config()
    assert cfg.base_url == "https://github.com/jaylfc/taOS/releases/download/native-latest"
    assert (
        cfg.release_url("native-abc1234", "x.tar")
        == "https://github.com/jaylfc/taOS/releases/download/native-abc1234/x.tar"
    )


def test_other_origin_drives_everything(tmp_path):
    other = Origin(
        repository="acme/phone",
        ref="refs/heads/phone",
        workflow="phone.yml",
        trigger="workflow_dispatch",
        downloads="https://example.invalid/dl",
        tag_prefix="phone-",
    )
    cfg = Config(origin=other)
    assert other.identity == "https://github.com/acme/phone/.github/workflows/phone.yml@refs/heads/phone"
    assert other.rolling == "https://example.invalid/dl/phone-latest"
    assert cfg.base_url == "https://example.invalid/dl/phone-latest"
    assert (
        cfg.release_url("phone-abc1234", "x.tar")
        == "https://example.invalid/dl/phone-abc1234/x.tar"
    )
    got = verify.command(cfg, Path("/tmp/bundle"), Path("/tmp/subject"))
    joined = " ".join(got)
    for bad in ("jaylfc/taOS", "native.yml", "refs/heads/native", "native-latest"):
        assert bad not in joined
    assert got[got.index("--certificate-identity") + 1] == "https://github.com/acme/phone/.github/workflows/phone.yml@refs/heads/phone"
    assert got[got.index("--certificate-github-workflow-repository") + 1] == "acme/phone"
    assert got[got.index("--certificate-github-workflow-ref") + 1] == "refs/heads/phone"
    assert got[got.index("--certificate-github-workflow-trigger") + 1] == "workflow_dispatch"


def test_origin_is_frozen():
    with pytest.raises(FrozenInstanceError):
        DESKTOP.repository = "other"


@pytest.mark.parametrize("missing", ["repository", "ref", "workflow", "trigger", "downloads", "tag_prefix"])
def test_origin_requires_each_field(missing):
    fields = {
        "repository": "acme/phone",
        "ref": "refs/heads/phone",
        "workflow": "phone.yml",
        "trigger": "workflow_dispatch",
        "downloads": "https://example.invalid/dl",
        "tag_prefix": "phone-",
    }
    del fields[missing]
    with pytest.raises(TypeError):
        Origin(**fields)


def test_source_shape():
    root = Path(__file__).resolve().parents[1] / "taos_update"
    sources = {p.name: ast.parse(p.read_text()) for p in root.glob("*.py")}
    origin_calls = []
    config_calls = []
    for name, tree in sources.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
                if called == "Origin":
                    origin_calls.append((name, node))
                if called == "Config":
                    config_calls.append((name, node))
    assert len(origin_calls) == 1 and origin_calls[0][0] == "config.py"
    for name, node in config_calls:
        assert name == "cli.py"
        assert not node.args and not node.keywords
    for name in ("config.py", "verify.py"):
        names = {
            node.attr if isinstance(node, ast.Attribute) else node.id
            for node in ast.walk(sources[name])
            if isinstance(node, (ast.Name, ast.Attribute))
        }
        assert "environ" not in names
        assert "getenv" not in names
        assert "argv" not in names


def _strict_cosign(tmp_path, origin: Origin) -> Path:
    # Accepts only when the command carries this exact origin. It refuses desktop
    # values, so a verify() that ignores cfg.origin fails this check.
    script = tmp_path / "cosign"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "args = sys.argv\n"
        "def val(flag):\n"
        "    return args[args.index(flag) + 1]\n"
        "ok = (\n"
        f"    val('--certificate-identity') == {origin.identity!r}\n"
        f"    and val('--certificate-github-workflow-repository') == {origin.repository!r}\n"
        f"    and val('--certificate-github-workflow-ref') == {origin.ref!r}\n"
        f"    and val('--certificate-github-workflow-trigger') == {origin.trigger!r}\n"
        ")\n"
        "sys.exit(0 if ok else 1)\n"
    )
    script.chmod(0o755)
    return script


def _cfg(tmp_path, origin, cosign):
    return Config(
        root=tmp_path / "root",
        base_url="http://example.invalid",
        cosign=str(cosign),
        trusted_root=tmp_path / "trusted_root.json",
        sys_dir=tmp_path / "sys",
        proc_dir=tmp_path / "proc",
        origin=origin,
    )


def test_verify_accepts_desktop(tmp_path):
    manifest = b"hello"
    (tmp_path / "trusted_root.json").write_text("{}")
    cosign = tmp_path / "cosign"
    cosign.write_text("#!/bin/sh\nexit 0\n")
    cosign.chmod(0o755)
    verify.verify(_cfg(tmp_path, DESKTOP, cosign), manifest, _attestation(manifest))


def test_verify_uses_origin(tmp_path):
    manifest = b"hello"
    other = Origin(
        repository="acme/phone",
        ref="refs/heads/phone",
        workflow="phone.yml",
        trigger="workflow_dispatch",
        downloads="https://example.invalid/dl",
        tag_prefix="phone-",
    )
    cosign = _strict_cosign(tmp_path, other)
    (tmp_path / "trusted_root.json").write_text("{}")
    # Goes red when verify.py ignores cfg.origin (it would pass desktop values).
    verify.verify(_cfg(tmp_path, other, cosign), manifest, _attestation(manifest))
