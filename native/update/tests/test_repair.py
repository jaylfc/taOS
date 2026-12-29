"""Putting a cut-off package step right: only the session package, never held up by anything else, and never
silent when the session package itself is broken. Real dpkg into a private root."""
import os
import subprocess

import pytest

from conftest import hand_install
from taos_update import apply, cli, repair as repairing, session, status, switch
from taos_update.config import UpdateError

P = "taos-desktop-session"
PRIVATE = ["--force-not-root", "--force-script-chrootless", "--log=/dev/null"]


@pytest.fixture(autouse=True)
def private_dpkg(cfg, monkeypatch):
    monkeypatch.setattr(repairing, "DPKG_FLAGS", PRIVATE)
    for name in ("info", "updates", "triggers"):
        (cfg.root / "var/lib/dpkg" / name).mkdir(parents=True, exist_ok=True)
    (cfg.root / "var/lib/dpkg/status").touch()


def package(tmp_path, name, version, postinst="exit 0", depends="", conffile=None):
    tree = tmp_path / f"{name}-{version}"
    (tree / "DEBIAN").mkdir(parents=True)
    control = f"Package: {name}\nVersion: {version}\nArchitecture: all\nMaintainer: x\nDescription: x\n"
    (tree / "DEBIAN/control").write_text(control + (f"Depends: {depends}\n" if depends else ""))
    (tree / "DEBIAN/postinst").write_text(f"#!/bin/sh\n{postinst}\n")
    (tree / "DEBIAN/postinst").chmod(0o755)
    if conffile:
        (tree / "etc").mkdir()
        (tree / "etc" / f"{name}.conf").write_text(conffile)
        (tree / "DEBIAN/conffiles").write_text(f"/etc/{name}.conf\n")
    deb = tmp_path / f"{name}_{version}.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(deb)], check=True, capture_output=True)
    return deb


def dpkg(cfg, *args, check=True):
    env = {**os.environ, "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "DEBIAN_FRONTEND": "noninteractive"}
    return subprocess.run(["dpkg", f"--root={cfg.root}", *PRIVATE, *args], check=check, capture_output=True,
                          text=True, env=env, stdin=subprocess.DEVNULL)


def state(cfg, name=P):
    done = subprocess.run(["dpkg-query", f"--admindir={cfg.root}/var/lib/dpkg", "-W", "-f=${db:Status-Status}", name],
                          capture_output=True, text=True)
    return done.stdout


def repair(cfg):
    cli.hooks(cfg).repair()          # what the program really runs


def break_other(cfg, tmp_path):
    dpkg(cfg, "-i", str(package(tmp_path, "other", "1", postinst="exit 1")), check=False)
    assert state(cfg, "other") == "half-configured"


def test_an_unrelated_broken_package_does_not_block(cfg, tmp_path):
    dpkg(cfg, "-i", str(package(tmp_path, P, "1")))
    break_other(cfg, tmp_path)
    repair(cfg)
    assert state(cfg) == "installed"


def test_nothing_to_configure_is_not_a_failure(cfg, tmp_path):
    repair(cfg)                                      # not installed at all
    dpkg(cfg, "-i", str(package(tmp_path, P, "1")))
    repair(cfg)


def test_our_own_edited_config_file_is_kept_without_a_question(cfg, tmp_path):
    dpkg(cfg, "-i", str(package(tmp_path, P, "1", conffile="one\n")))
    (cfg.root / f"etc/{P}.conf").write_text("mine\n")
    dpkg(cfg, "--unpack", str(package(tmp_path, P, "2", conffile="two\n")))       # cut off here
    repair(cfg)
    assert state(cfg) == "installed" and (cfg.root / f"etc/{P}.conf").read_text() == "mine\n"


def test_what_it_needs_is_configured_with_it(cfg, tmp_path):
    dpkg(cfg, "--unpack", str(package(tmp_path, "needed", "1")))
    dpkg(cfg, "--unpack", str(package(tmp_path, P, "1", depends="needed (>= 1)")))
    repair(cfg)
    assert state(cfg) == state(cfg, "needed") == "installed"


def test_our_own_package_that_cannot_be_configured_is_a_failure(cfg, tmp_path):
    dpkg(cfg, "--unpack", str(package(tmp_path, P, "1", postinst="exit 1")))
    with pytest.raises(UpdateError, match="session package"):
        repair(cfg)


class Step:
    """A session step that was cut off: it leaves the package unpacked, and its postinst fails."""

    def __init__(self, cfg, deb):
        self.cfg, self.deb = cfg, deb

    def save(self, undo):
        session.save_tree(self.cfg, undo)

    def apply(self, undo):
        dpkg(self.cfg, "--unpack", str(self.deb))
        raise UpdateError("Installing the session package failed.")


def test_it_puts_the_files_back_and_does_not_block_the_next_try(cfg, server, tmp_path):
    hand_install(cfg.root)
    server.publish("a" * 40, 10, "new")
    broken = package(tmp_path, P, "2", postinst="exit 1")
    hooks = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, pace=lambda n: None, who={},
                        session=lambda c, m, d: Step(cfg, broken), repair=lambda: cli.hooks(cfg).repair())
    with pytest.raises(UpdateError, match="session package"):
        apply.install(cfg, "a" * 40, hooks)
    assert not switch.journal_path(cfg).exists(), "kept for good, it would block every later update and Go back"
    assert any("session package" in h["result"] for h in status.history(cfg))
    hooks.session = None
    apply.install(cfg, "a" * 40, hooks)


def test_the_boot_recovery_still_checks_the_sign_in_trial(cfg, monkeypatch):
    checked = []
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cli.apply, "recover", lambda c, h: (_ for _ in ()).throw(UpdateError("broken")))
    monkeypatch.setattr(cli.session, "boot_check", lambda c, journal=None, boot_id=None: checked.append(1))
    assert cli.main(["recover"], cfg) == 1 and checked == [1]


def test_apt_failing_over_another_package_does_not_undo_a_configured_session_package(cfg, tmp_path, monkeypatch):
    deb = package(tmp_path, P, "2")
    apt = tmp_path / "apt"
    apt.write_text(f"#!/bin/sh\ncase \" $* \" in *\" -s \"*) exit 0;; esac\n"
                   f"dpkg --root={cfg.root} {' '.join(PRIVATE)} -i {deb} </dev/null\n"
                   "echo 'E: Sub-process /usr/bin/dpkg returned an error code (1)' >&2\nexit 100\n")
    apt.chmod(0o755)
    session.Install(cfg, deb, None, apt=str(apt)).apply(cfg.state_dir / "undo/1")
    assert state(cfg) == "installed"


def test_apt_failing_without_touching_ours_is_still_a_failure(cfg, tmp_path):
    dpkg(cfg, "-i", str(package(tmp_path, P, "2")))             # the same version, so dpkg alone looks fine
    apt = tmp_path / "apt"
    apt.write_text("#!/bin/sh\ncase \" $* \" in *\" -s \"*) exit 0;; esac\necho 'E: lock' >&2\nexit 100\n")
    apt.chmod(0o755)
    with pytest.raises(UpdateError, match="Installing the session package"):
        session.Install(cfg, tmp_path / f"{P}_2.deb", None, apt=str(apt)).apply(cfg.state_dir / "undo/1")


def test_a_half_set_up_package_of_the_same_version_can_be_installed_again(cfg, tmp_path):
    """apt 3.0 stops with "No file name for" when asked to reinstall over its own half configured copy."""
    flag = tmp_path / "failing"
    flag.write_text("")
    deb = package(tmp_path, P, "2", postinst=f"[ ! -e {flag} ]")
    dpkg(cfg, "-i", str(deb), check=False)
    assert state(cfg) == "half-configured"
    flag.unlink()
    apt = tmp_path / "apt"
    apt.write_text(f"#!/bin/sh\ncase \" $* \" in *\" -s \"*) exit 0;; esac\n"
                   f"[ \"$(dpkg-query --admindir={cfg.root}/var/lib/dpkg -W -f='${{db:Status-Status}}' {P})\" = installed ]"
                   " || { echo 'E: Internal Error, No file name for it' >&2; exit 100; }\n")
    apt.chmod(0o755)
    session.Install(cfg, deb, None, apt=str(apt)).apply(cfg.state_dir / "undo/1")
    assert state(cfg) == "installed"
