"""Adoption over the owner's real path lists (paths only, backups and private script names removed)."""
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
    server.publish(A, 10, "new", files={p: (b"bundle " + p.encode(), 0o755) for p in bundle})
    apply.install(cfg, A, HOOKS)
    after = view(cfg.root)
    for path in pc:
        want = b"bundle " if path in bundle else b"pc "
        assert after.get(path) == want + path.encode(), path
    only_pc = set(pc) - set(bundle)
    assert "opt/taos/shell/bin/taos-overview-desktop" in only_pc and "opt/taos/qt/lib/libQt6Positioning.so.6" in only_pc
