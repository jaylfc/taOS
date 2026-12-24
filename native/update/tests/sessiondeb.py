"""A real session package in a release, for tests that drive the real session step."""
import json
import subprocess
from pathlib import Path

from conftest import sha

KWIN = Path(__file__).resolve().parents[2] / "kwin/session/taos-kwin-session"


def publish(server, tmp_path, commit, build, tag, listed):
    """A release whose session package ships `listed` as its component list."""
    server.publish(commit, build, tag)
    tree = tmp_path / f"deb-{build}"
    (tree / "DEBIAN").mkdir(parents=True)
    (tree / "DEBIAN/control").write_text(f"Package: taos-desktop-session\nVersion: {build}\nArchitecture: all\n"
                                         "Maintainer: x\nDescription: x\n")
    (tree / "opt/taos/kwin/bin").mkdir(parents=True)
    (tree / "opt/taos/kwin/bin/taos-kwin-session").write_bytes(KWIN.read_bytes())
    (tree / "opt/taos/kwin/shell.env").write_text(f'TAOS_SHELL_COMPONENTS="{listed}"\n')
    name = f"taos-desktop-session-{commit[:7]}.deb"
    deb = server.releases / f"native-{commit[:7]}" / name
    subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(deb)], check=True, capture_output=True)
    manifest = json.loads((server.dir / "update-manifest.json").read_text())
    server.republish({**manifest, "session_deb": {"name": name, "sha256": sha(deb.read_bytes()),
                                                  "version": str(build)}})
    return deb
