import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import hand_install, release_files, view
from taos_update import apply, status
from taos_update.config import UpdateError

A, B = "a" * 40, "b" * 40
HEALTHY = apply.Hooks(health=lambda cfg: (True, ""), prove=lambda cfg, files: None,
                      session=None, pace=lambda n: None, who={"user": "tester", "session": "5"})


def hooks(**kw):
    return apply.Hooks(**{**HEALTHY.__dict__, **kw})


@pytest.fixture
def old(cfg, server):
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    return view(cfg.root)


def assert_new(cfg, before):
    after = view(cfg.root)
    assert after["opt/taos/shell/bin/taos-bar"] == b"bar new"
    assert after["opt/taos/qt/lib/libQt6Core.so.6"] == b"qt new"
    assert after["usr/local/bin/taos-settings"] == b"#!/bin/sh\n# wrapper new\n"
    assert after["usr/share/taos/themes/neural/theme.json"] == b'{"t":"new"}'
    for kept in ("opt/taos/shell/bin/taos-overview-desktop", "usr/local/bin/taos-quickfix", "etc/taos/shell.env",
                 "opt/taos/kwin/shell.env"):
        assert after[kept] == before[kept], kept


def test_install_switches_everything_and_keeps_local_pieces_and_settings(cfg, old):
    apply.install(cfg, A, HEALTHY)
    assert_new(cfg, old)
    for name in ("shell", "apps", "qt"):
        assert os.readlink(cfg.opt / name) == f"current/{name}"
    assert os.readlink(cfg.opt / "current") == f"versions/{A[:7]}-10"
    assert not (cfg.opt / "shell/bin/taos-bar.prev-20261201").exists()
    got = status.status(cfg)
    assert got["installed"] == A[:7] and got["can_go_back"] and got["previous"] == "installed by hand"
    assert [h["result"] for h in got["history"]] == ["installed"]
    assert got["history"][0]["user"] == "tester" and got["progress"]["phase"] == "done"


def test_the_hand_install_is_still_there_byte_for_byte(cfg, old):
    apply.install(cfg, A, HEALTHY)
    kept = list((cfg.opt / "pre-update").glob("shell-*/bin/taos-bar.prev-20261201"))
    assert kept and kept[0].read_bytes() == b"junk backup"


def test_unchanged_files_are_not_written_again(cfg, old):
    inode = os.stat(cfg.opt / "shell/bin/taos-dock").st_ino
    apply.install(cfg, A, HEALTHY)
    assert os.stat(cfg.opt / "shell/bin/taos-dock").st_ino == inode


def test_go_back_restores_the_hand_install_and_the_next_version_is_offered_again(cfg, old):
    apply.install(cfg, A, HEALTHY)
    apply.back(cfg, HEALTHY)
    assert view(cfg.root) == {k: v for k, v in old.items() if ".bak" not in k and ".prev" not in k}
    got = status.status(cfg)
    assert got["installed"] is None and not got["can_go_back"]
    assert got["history"][0]["result"] == "went back"
    with pytest.raises(UpdateError):
        apply.back(cfg, HEALTHY)


def test_a_second_update_goes_back_one_version(cfg, server, old):
    apply.install(cfg, A, HEALTHY)
    first = view(cfg.root)
    server.publish(B, 11, "newer")
    apply.install(cfg, B, HEALTHY)
    assert view(cfg.root)["opt/taos/shell/bin/taos-bar"] == b"bar newer"
    apply.back(cfg, HEALTHY)
    assert view(cfg.root) == first


def test_bar_does_not_start_goes_back_by_itself(cfg, old):
    seen = []

    def health(c):
        seen.append((c.opt / "shell/bin/taos-bar").read_bytes())
        return (len(seen) > 1, "taos-bar did not start")

    with pytest.raises(UpdateError, match="taos-bar did not start"):
        apply.install(cfg, A, hooks(health=health))
    assert seen == [b"bar new", b"bar old"]
    assert view(cfg.root)["opt/taos/shell/bin/taos-bar"] == b"bar old"
    assert view(cfg.root)["usr/local/bin/taos-settings"] == old["usr/local/bin/taos-settings"]
    assert status.status(cfg)["history"][0]["result"] == "went back after failure"
    assert status.status(cfg)["progress"]["phase"] == "failed"


@pytest.mark.parametrize("change,match", [
    (dict(tamper_bundle=True), "checksum"), (dict(refuse=True), "not signed"),
    (dict(predicate="https://example.invalid/other"), "something else")])
def test_refused_before_anything_changes(cfg, server, change, match):
    hand_install(cfg.root)
    before = view(cfg.root)
    server.publish(A, 10, "new", **change)
    with pytest.raises(UpdateError, match=match):
        apply.install(cfg, A, HEALTHY)
    assert view(cfg.root) == before and not (cfg.opt / "current").exists()
    assert status.status(cfg)["progress"]["phase"] == "failed"


def test_an_older_signed_build_is_never_installed(cfg, server, old):
    apply.install(cfg, A, HEALTHY)
    server.publish(B, 9, "stale")
    with pytest.raises(UpdateError, match="not newer"):
        apply.install(cfg, B, HEALTHY)


def test_the_offered_commit_must_still_be_the_newest(cfg, old):
    with pytest.raises(UpdateError, match="newer"):
        apply.install(cfg, B, HEALTHY)


@pytest.mark.parametrize("member,kind", [
    ("/etc/passwd", "file"), ("opt/taos/shell/../../../etc/x", "file"), ("opt/taos/shell/bin/x", "setuid"),
    ("opt/taos/shell/bin/x", "device"), ("opt/taos/shell/bin/x", "escaping-link"), ("opt/taos/shell/bin/x", "abs-link")])
def test_a_hostile_archive_changes_nothing(cfg, server, old, member, kind):
    import io, json, tarfile
    from conftest import sha
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        info = tarfile.TarInfo(member)
        if kind == "setuid":
            info.mode = 0o4755
        elif kind == "device":
            info.type = tarfile.CHRTYPE
        elif kind.endswith("link"):
            info.type = tarfile.SYMTYPE
            info.linkname = "../../../../etc/passwd" if kind == "escaping-link" else "/etc/passwd"
        tar.addfile(info, io.BytesIO(b""))
    data = subprocess.run(["zstd", "-q", "-c"], input=raw.getvalue(), capture_output=True, check=True).stdout
    manifest = json.loads((server.dir / "update-manifest.json").read_text())
    (server.releases / f"native-{A[:7]}" / manifest["bundle"]["name"]).write_bytes(data)
    server.republish({**manifest, "bundle": {**manifest["bundle"], "sha256": sha(data), "size": len(data)}})
    with pytest.raises(UpdateError, match="unsafe"):
        apply.install(cfg, A, HEALTHY)
    assert view(cfg.root) == old


DRIVER = """
import os, signal, sys
sys.path[:0] = [{tests!r}, {pkg!r}]
from pathlib import Path
from taos_update import apply
from taos_update.config import Config
cfg = Config(root=Path({root!r}), base_url={url!r}, cosign={cosign!r}, trusted_root=Path({tr!r}),
             sys_dir=Path({root!r}) / "sys", proc_dir=Path({root!r}) / "proc", owner=os.geteuid())
seen = []
def at(step):
    seen.append(step)
    if len(seen) == {kill_at}:
        os.kill(os.getpid(), signal.SIGKILL)
apply.at = at
hooks = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={{}})
{action}
print(len(seen), *seen)
"""


def drive(cfg, kill_at, action):
    here = Path(__file__).parent
    code = DRIVER.format(tests=str(here), pkg=str(here.parent), root=str(cfg.root), url=cfg.base_url,
                         cosign=cfg.cosign, tr=str(cfg.trusted_root), kill_at=kill_at, action=action)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)


def reset(cfg):
    import shutil
    shutil.rmtree(cfg.root)
    cfg.root.mkdir()
    hand_install(cfg.root)


def live(cfg):
    return {k: v for k, v in view(cfg.root).items() if ".bak" not in k and ".prev" not in k}


@pytest.mark.skipif(os.environ.get("TAOS_UPDATE_PROCESS_TESTS") != "1", reason="ends processes: container or CI only")
@pytest.mark.parametrize("verb", ["install", "back"])
def test_killed_at_every_step_recovery_leaves_a_whole_version(cfg, server, verb):
    """SIGKILL (a power cut) at each named step, then recover: the live view is exactly old or exactly new."""
    server.publish(A, 10, "new")
    reset(cfg)
    old_view = live(cfg)
    apply.install(cfg, A, HEALTHY)
    new_view = live(cfg)

    def prepare():
        reset(cfg)
        if verb == "back":
            apply.install(cfg, A, HEALTHY)

    action = f"apply.install(cfg, {A!r}, hooks)" if verb == "install" else "apply.back(cfg, hooks)"
    prepare()
    done = drive(cfg, 0, action)
    assert done.returncode == 0, done.stderr
    steps = done.stdout.split()[1:]
    assert len(steps) >= 6, steps
    for number, step in enumerate(steps, 1):
        prepare()
        killed = drive(cfg, number, action)
        assert killed.returncode == -signal.SIGKILL, (step, killed.stderr)
        apply.recover(cfg, HEALTHY)
        assert live(cfg) in (old_view, new_view), step
        for name in ("shell", "apps", "qt"):
            assert (cfg.opt / name).is_dir(), step
        at_new = live(cfg) == new_view
        assert (status.status(cfg)["installed"] == A[:7]) == at_new, step
        # and the same request succeeds afterwards
        if at_new == (verb == "back"):
            apply.install(cfg, A, HEALTHY) if verb == "install" else apply.back(cfg, HEALTHY)
            assert live(cfg) == (new_view if verb == "install" else old_view), step


def test_a_first_install_that_fails_leaves_the_folders_as_they_were(cfg, old):
    inode = os.stat(cfg.opt / "shell").st_ino
    with pytest.raises(UpdateError):
        apply.install(cfg, A, hooks(health=lambda c: (False, "taos-bar did not start")))
    assert os.stat(cfg.opt / "shell").st_ino == inode and view(cfg.root) == old
    for name in ("shell", "apps", "qt"):
        assert not (cfg.opt / name).is_symlink()
    assert not (cfg.opt / "current").is_symlink() and not (cfg.opt / "pre-update").exists()
    apply.install(cfg, A, HEALTHY)          # and it can be tried again
    assert_new(cfg, old)


def test_a_full_disk_after_adopting_undoes_the_adoption(cfg, old, monkeypatch):
    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(apply.switch, "desired_from", full)
    with pytest.raises(OSError):
        apply.install(cfg, A, HEALTHY)
    assert view(cfg.root) == old and not (cfg.opt / "current").is_symlink()


def test_a_bar_replaced_by_hand_and_its_saved_copy_survive_install_and_go_back(cfg, old):
    """native/kwin/install-pairing-dialog.sh: a newer taos-bar, the old one and a hash file beside it."""
    bin_ = cfg.opt / "shell/bin"
    (bin_ / "taos-bar").write_bytes(b"bar with the pairing dialog")
    (bin_ / "taos-bar.before-pairing").write_bytes(b"bar old")
    (bin_ / "taos-bar.pairing-sha").write_bytes(b"d9b69ff9")
    before = view(cfg.root)
    with pytest.raises(UpdateError):
        apply.install(cfg, A, hooks(health=lambda c: (False, "no")))
    assert view(cfg.root) == before
    apply.install(cfg, A, HEALTHY)
    after = view(cfg.root)
    assert after["opt/taos/shell/bin/taos-bar"] == b"bar new"
    for name in ("taos-bar.before-pairing", "taos-bar.pairing-sha"):
        assert after[f"opt/taos/shell/bin/{name}"] == before[f"opt/taos/shell/bin/{name}"]
    apply.back(cfg, HEALTHY)
    back = view(cfg.root)
    for name in ("taos-bar", "taos-bar.before-pairing", "taos-bar.pairing-sha"):
        assert back[f"opt/taos/shell/bin/{name}"] == before[f"opt/taos/shell/bin/{name}"]
