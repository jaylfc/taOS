"""Adoption over the owner's real path lists (paths only, backups and private script names removed)."""
import os
from pathlib import Path

from conftest import sha, view
from taos_update import apply

FIXTURES = Path(__file__).parent / "fixtures"
A = "a" * 40
HOOKS = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


def test_every_file_on_the_hand_installed_desktop_still_resolves(cfg, server):
    pc = (FIXTURES / "pc-paths.txt").read_text().split()
    bundle = (FIXTURES / "bundle-paths.txt").read_text().split()
    for path in pc:
        p = cfg.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"pc " + path.encode())
    # as a hand install really is: links between files, some of them somebody's own or writable by others
    lib = cfg.root / "opt/taos/qt/lib"
    os.symlink("libQt6Core.so.6", lib / "libQt6Core.so")
    os.symlink("/nowhere/at/all", cfg.root / "opt/taos/shell/bin/taos-dangling")
    loose = sorted(set(pc) - set(bundle))
    for number, path in enumerate(loose):
        if number % 3 == 0:
            (cfg.root / path).chmod(0o666)
        if os.geteuid() == 0 and number % 3 == 1:
            os.chown(cfg.root / path, 1000, 1000)
    server.publish(A, 10, "new", files={p: (b"bundle " + p.encode(), 0o755) for p in bundle})
    apply.install(cfg, A, HOOKS)
    after = view(cfg.root)
    for path in pc:
        want = b"bundle " if path in bundle else b"pc "
        assert after.get(path) == want + path.encode(), path
    assert os.readlink(cfg.opt / "qt/lib/libQt6Core.so") == "libQt6Core.so.6"
    assert os.readlink(cfg.opt / "shell/bin/taos-dangling") == "/nowhere/at/all"
    for found in (cfg.opt / "versions").rglob("*"):
        if found.is_file() and not found.is_symlink():
            assert found.stat().st_uid == os.geteuid() and not found.stat().st_mode & 0o022, found
    only_pc = set(pc) - set(bundle)
    assert "opt/taos/shell/bin/taos-overview-desktop" in only_pc and "opt/taos/qt/lib/libQt6Positioning.so.6" in only_pc
