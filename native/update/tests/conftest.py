"""Fake root, fake release server (a directory read over file://) and fake cosign, handed to the engine by the
tests. The shipped program has no switch for any of these."""
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from taos_update.config import Config  # noqa: E402

FAKE_COSIGN = """#!/bin/sh
# stands in for cosign: refuses when the bundle says so
for a in "$@"; do last=$a; done
grep -q '"refuse"' "$(echo "$@" | sed 's/.*--bundle \\([^ ]*\\).*/\\1/')" && { echo "no matching CertificateIdentity" >&2; exit 1; }
echo "Verified OK"
"""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_bundle(path: Path, files: dict) -> bytes:
    """files: archive path -> (bytes, mode). Written as tar.zst like the CI bundle."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
    out = subprocess.run(["zstd", "-q", "-c"], input=raw.getvalue(), capture_output=True, check=True).stdout
    path.write_bytes(out)
    return out


def release_files(tag: str) -> dict:
    return {
        "opt/taos/shell/bin/taos-bar": (f"bar {tag}".encode(), 0o755),
        "opt/taos/shell/bin/taos-dock": (b"dock unchanged", 0o755),
        "opt/taos/apps/bin/taos-settings": (f"settings {tag}".encode(), 0o755),
        "opt/taos/apps/lib/libtaosqt.so.0": (f"lib {tag}".encode(), 0o644),
        "opt/taos/qt/lib/libQt6Core.so.6": (f"qt {tag}".encode(), 0o644),
        "usr/local/bin/taos-settings": (f"#!/bin/sh\n# wrapper {tag}\n".encode(), 0o755),
        "usr/share/taos/themes/neural/theme.json": (f'{{"t":"{tag}"}}'.encode(), 0o644),
        "opt/taos/kwin/shell.env": (b"packaged, never written by us", 0o644),
        "etc/taos/shell.env": (b"QT_PLUGIN_PATH=/opt/taos/qt/plugins\n", 0o644),
    }


class Server:
    """<releases>/native-latest/ is the rolling release; each version's files are in <releases>/native-<sha7>/."""

    def __init__(self, directory: Path):
        self.releases = directory
        self.dir = directory / "native-latest"
        self.dir.mkdir(parents=True)

    def _release(self, commit):
        path = self.releases / f"native-{commit[:7]}"
        path.mkdir(exist_ok=True)
        return path

    def republish(self, manifest: dict):
        """A correctly signed release with this manifest (a hostile archive our own CI might have built)."""
        data = json.dumps(manifest).encode()
        (self.dir / "update-manifest.json").write_bytes(data)
        statement = {"predicateType": "https://slsa.dev/provenance/v1", "subject": [{"digest": {"sha256": sha(data)}}]}
        (self.dir / "update-manifest.sigstore.json").write_text(json.dumps(
            {"dsseEnvelope": {"payload": base64.b64encode(json.dumps(statement).encode()).decode()}}))

    def publish(self, commit: str, build: int, tag: str, files=None, refuse=False, changes=None,
                predicate="https://slsa.dev/provenance/v1", tamper_bundle=False, qt="6.12.1"):
        name = f"taos-native-{commit[:7]}-amd64.tar.zst"
        data = make_bundle(self._release(commit) / name, files or release_files(tag))
        manifest = json.dumps({
            "scheme": "taos-update-manifest", "version": 1, "commit": commit, "build": build, "qt": qt,
            "release": f"native-{commit[:7]}",
            "bundle": {"name": name, "sha256": sha(data), "size": len(data)}, "session_deb": None,
            "changes": changes or [{"id": tag, "title": f"Change {tag}", "text": "Plain words."}],
        }).encode()
        (self.dir / "update-manifest.json").write_bytes(manifest)
        statement = {"predicateType": predicate, "subject": [{"name": "update-manifest.json",
                                                              "digest": {"sha256": sha(manifest)}}]}
        bundle = {"dsseEnvelope": {"payload": base64.b64encode(json.dumps(statement).encode()).decode()}}
        if refuse:
            bundle["refuse"] = True
        (self.dir / "update-manifest.sigstore.json").write_text(json.dumps(bundle))
        if tamper_bundle:
            (self._release(commit) / name).write_bytes(data + b"x")


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path / "server")


@pytest.fixture
def cfg(tmp_path, server):
    cosign = tmp_path / "cosign"
    cosign.write_text(FAKE_COSIGN)
    cosign.chmod(0o755)
    root = tmp_path / "root"
    root.mkdir()
    return Config(root=root, base_url=server.dir.as_uri(), cosign=str(cosign),
                  trusted_root=tmp_path / "trusted_root.json", sys_dir=tmp_path / "sys", proc_dir=tmp_path / "proc",
                  owner=os.geteuid())


def hand_install(root: Path, tag="old"):
    """A desktop installed by hand, like the owner's: real directories, local pieces, person settings."""
    files = {k: v for k, v in release_files(tag).items() if not k.startswith(("etc/", "opt/taos/kwin"))}
    files.update({
        "opt/taos/shell/bin/taos-overview-desktop": (b"local piece", 0o755),
        "opt/taos/shell/bin/taos-bar.prev-20261201": (b"junk backup", 0o755),
        "opt/taos/shell/bin.bak-20261122/taos-bar": (b"junk dir", 0o755),
        "usr/local/bin/taos-quickfix": (b"local script", 0o755),
        "etc/taos/shell.env": (b"TAOS_URL=http://controller.example:6969\n", 0o644),
        "opt/taos/kwin/shell.env": (b"hand edited list", 0o644),
    })
    for name, (data, mode) in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        os.chmod(p, mode)


def view(root: Path) -> dict:
    """What the running desktop sees: every file under the live paths, through the links."""
    out = {}
    for top in ("opt/taos/shell", "opt/taos/apps", "opt/taos/qt", "usr/local/bin", "usr/local/share", "usr/share/taos",
                "etc/taos", "opt/taos/kwin"):
        base = root / top
        for dirpath, _, names in os.walk(os.path.realpath(base)):
            for n in names:
                rel = f"{top}/{os.path.relpath(os.path.join(dirpath, n), os.path.realpath(base))}"
                if os.path.exists(os.path.join(dirpath, n)):      # not a link that points nowhere
                    out[rel] = Path(dirpath, n).read_bytes()
    return out
