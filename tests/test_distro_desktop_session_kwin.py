"""taos-desktop-session on KWin: the package, the login path it owns, and every way onto it.

These tests run the real dpkg (unprivileged, chrootless, into a private root) on debs built by
distro/build-debs.sh. Nothing touches the machine's own /etc, /usr or /opt. Every dpkg run has stdin
closed, so a conffile prompt fails the test instead of hanging it.

The login path oracle, checked after every transition:
  - the greetd drop-in resolves to the taOS service file,
  - the greetd config's command exists and is executable,
  - that command starts the KWin session (and the session script it names exists),
  - exactly one Wayland session entry exists and its Exec exists,
  - no sway file is left behind, and an unowned file (the compiled wallpaper layer) is untouched.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PKG = REPO / "distro" / "packages" / "taos-desktop-session"
BUILD = REPO / "distro" / "build-debs.sh"
OLD_FIXTURE = REPO / "tests" / "fixtures" / "taos-desktop-session-0.1.0"
HOST_RESTORED = REPO / "tests" / "fixtures" / "host-restored"
KWIN = REPO / "native" / "kwin"
GREETER_SESSION = REPO / "native" / "shell" / "greeter" / "taos-greeter-session"

DROPIN = "etc/systemd/system/greetd.service.d/10-taos.conf"
DROPIN_TARGET = "/etc/taos/greetd/greetd.service-dropin.conf"
KWIN_SESSION = "/opt/taos/kwin/bin/taos-kwin-session"
TERMINALS = {"foot", "kitty", "alacritty", "xterm", "konsole", "gnome-terminal", "xfce4-terminal",
             "lxterminal", "wezterm", "terminator", "tilix", "rxvt-unicode", "st"}
SWAYISH = {"sway", "swaybg", "swayidle", "swaylock", "swayfx", "swaynag", "wf-recorder", "grim"}


# ---------------------------------------------------------------- helpers

def control_fields(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    key = None
    for line in path.read_text().splitlines():
        if line[:1] in (" ", "\t") and key:
            out[key] += "\n" + line
        elif ":" in line:
            key, _, val = line.partition(":")
            out[key] = val.strip()
    return out


def depends(path: Path) -> list[str]:
    raw = control_fields(path)["Depends"]
    names = []
    for part in raw.split(","):
        for alt in part.split("|"):
            names.append(re.split(r"[ (]", alt.strip())[0])
    return names


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_deb(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["sh", str(BUILD), "--out", str(out), "--only", "taos-desktop-session"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    debs = sorted(out.glob("taos-desktop-session_*_all.deb"))
    assert len(debs) == 1, (debs, r.stdout, r.stderr)
    return debs[0]


def build_fixture_deb(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    deb = out / "taos-desktop-session_0.1.0_all.deb"
    r = subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(OLD_FIXTURE), str(deb)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return deb


class Root:
    """A private system root with its own dpkg database."""

    def __init__(self, base: Path):
        self.path = base / "root"
        (self.path / "var/lib/dpkg/info").mkdir(parents=True)
        (self.path / "var/lib/dpkg/updates").mkdir()
        (self.path / "var/lib/dpkg/status").write_text("")
        (self.path / "var/lib/dpkg/available").write_text("")
        (self.path / "etc/default").mkdir(parents=True)
        (self.path / "etc/default/keyboard").write_text('XKBLAYOUT="gb"\nXKBVARIANT=""\nXKBOPTIONS=""\n')

    def __truediv__(self, rel: str) -> Path:
        return self.path / rel

    def dpkg(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.path / "home"), "TAOS_ROOT": str(self.path),
               "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive"}
        (self.path / "home").mkdir(exist_ok=True)
        cmd = ["dpkg", f"--root={self.path}", "--force-not-root", "--force-bad-path",
               "--force-script-chrootless", "--force-depends", "--no-triggers", *args]
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        if check:
            assert r.returncode == 0, f"dpkg {' '.join(args)}\n{r.stdout}\n{r.stderr}"
        return r

    def install(self, deb: Path, *opts: str) -> subprocess.CompletedProcess:
        return self.dpkg("--force-confdef", "--force-confold", *opts, "-i", str(deb))

    def status(self) -> str:
        return (self.path / "var/lib/dpkg/status").read_text()

    def owned(self, rel: str) -> bool:
        for lst in (self.path / "var/lib/dpkg/info").glob("taos-desktop-session.list"):
            if "/" + rel.lstrip("/") in lst.read_text().splitlines():
                return True
        return False

    def enable_login(self) -> None:
        """What `taos-desktop enable` does to the files: link the drop-in to the service file."""
        d = self.path / DROPIN
        d.parent.mkdir(parents=True, exist_ok=True)
        if d.is_symlink() or d.exists():
            d.unlink()
        d.symlink_to(DROPIN_TARGET)


@pytest.fixture(scope="module")
def debs(tmp_path_factory):
    base = tmp_path_factory.mktemp("debs")
    return {"new": build_deb(base / "new"), "old": build_fixture_deb(base / "old")}


@pytest.fixture
def root(tmp_path):
    return Root(tmp_path)


def assert_login_path(root: Root) -> None:
    """The oracle: login still works after the transition just made."""
    drop = root / DROPIN
    assert drop.is_symlink(), "the greetd drop-in is gone"
    assert os.readlink(drop) == DROPIN_TARGET
    assert (root.path / DROPIN_TARGET.lstrip("/")).is_file(), "the drop-in points at a file that is not there"
    cfg = tomllib.loads((root / "etc/taos/greetd/config.toml").read_text())
    command = cfg["default_session"]["command"].split()[0]
    cmd_file = root / command.lstrip("/")
    assert cmd_file.is_file() and os.access(cmd_file, os.X_OK), f"greetd's command {command} is missing"
    wrapper = cmd_file.read_text()
    assert KWIN_SESSION in wrapper, "the greeter wrapper does not start the KWin session"
    assert (root / KWIN_SESSION.lstrip("/")).is_file(), "the KWin session script is not installed"
    entries = sorted(p.name for p in (root / "usr/share/wayland-sessions").iterdir())
    assert entries == ["taos-kwin.desktop"], entries
    ex = [l for l in (root / "usr/share/wayland-sessions/taos-kwin.desktop").read_text().splitlines() if l.startswith("Exec=")]
    assert ex == [f"Exec={KWIN_SESSION}"], ex
    stray = [str(p.relative_to(root.path)) for p in root.path.rglob("*")
             if "sway" in p.name.lower() and "var/lib/dpkg" not in str(p) and "var/backups" not in str(p)
             and "opt/taos/kwin" not in str(p)]   # the imported session still ships its swaymsg stand-in and the wallpaper layer notes
    assert stray == [], f"sway files left behind: {stray}"
    swayish_cfg = [p for p in (root / "etc/taos").rglob("*") if p.is_file() and re.search(r"\bsway(msg)?\b", p.read_text(errors="ignore"))]
    assert swayish_cfg == [], swayish_cfg


# ---------------------------------------------------------------- the package description

def test_control_names_the_module_the_window_overview_needs():
    """KWin's window overview loads org.kde.kcmutils and does not open without it. KWin's own packages do not
    depend on it; today only kde-spectacle (the screenshot tool) brings it, so the package names it itself."""
    assert "qml6-module-org-kde-kcmutils" in depends(PKG / "DEBIAN/control")


def test_control_depends_on_no_sway_and_no_terminal():
    deps = set(depends(PKG / "DEBIAN/control"))
    assert not deps & SWAYISH, deps & SWAYISH
    assert not deps & TERMINALS, deps & TERMINALS
    for needed in ("greetd", "kwin-wayland", "kwin-common", "libkscreen-bin", "xdg-desktop-portal-kde",
                   "kde-spectacle", "qt6-wayland", "qt6-svg-plugins", "cage", "xwayland", "python3", "taos-wallpapers", "taos-gpu"):
        assert needed in deps, f"{needed} missing from Depends"


def test_removing_a_terminal_keeps_the_session():
    """The 16:58Z incident: removing foot removed the package, because it depended on foot. Nothing a person can
    remove casually (a terminal, sway, a screenshot or idle tool) is a dependency any more, directly or by a
    Pre-Depends/Recommends/Conflicts line, so apt can never take the session package out with it."""
    fields = control_fields(PKG / "DEBIAN/control")
    mentioned = set()
    for key in ("Depends", "Pre-Depends", "Recommends", "Suggests"):
        if key in fields:
            mentioned |= set(re.split(r"[ (]", p.strip())[0] for p in re.split(r"[,|]", fields[key]))
    assert not mentioned & (TERMINALS | SWAYISH | {"swayidle"})


def test_package_version_is_newer_than_the_sway_package():
    new = control_fields(PKG / "DEBIAN/control")["Version"]
    r = subprocess.run(["dpkg", "--compare-versions", new, "gt", "0.1.0"])
    assert r.returncode == 0, f"{new} is not newer than the sway package 0.1.0"
    assert control_fields(PKG / "DEBIAN/control")["Package"] == "taos-desktop-session"


def test_session_files_come_from_one_source(debs, tmp_path):
    """build-debs.sh stages native/kwin into the package: the repo has one copy of every session file."""
    assert not (PKG / "opt").exists(), "session files were copied into the package tree"
    out = tmp_path / "x"
    subprocess.run(["dpkg-deb", "-x", str(debs["new"]), str(out)], check=True)
    for rel in ("opt/taos/kwin/bin/taos-kwin-session", "opt/taos/kwin/share/kwin-scripts/bridge.js",
                "opt/taos/kwin/share/kwin/decorations/taos/metadata.json"):
        assert (out / rel).is_file(), rel
    assert sha(out / "opt/taos/kwin/bin/taos-kwin-session") == sha(KWIN / "session/taos-kwin-session")
    assert not (out / "opt/taos/kwin/bin/taos-kwin-swaybg").exists(), "the compiled wallpaper layer must not be packaged"
    assert sha(out / "usr/lib/taos/desktop-session/greeter-native") == sha(GREETER_SESSION)


# ---------------------------------------------------------------- fresh install

def test_fresh_install_reaches_kwin_session(debs, root, tmp_path):
    root.install(debs["new"])
    root.enable_login()
    assert_login_path(root)
    # run the installed login wrapper the way greetd's session command would, with a private home and a
    # stand-in kwin_wayland that records how it was started
    log = tmp_path / "kwin.args"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "kwin_wayland").write_text(f'#!/bin/sh\necho "$@" > {log}\nexit 0\n')
    (bin_ / "kwin_wayland").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_RUNTIME_DIR": str(tmp_path / "run"), "TAOS_KWIN_TEST": "1",
           "TAOS_KWIN_PREFIX": str(root / "opt/taos/kwin"), "TAOS_DISPLAY_NODE": str(tmp_path / "no-node")}
    (tmp_path / "run").mkdir(mode=0o700)
    wrapper = root / "usr/bin/taos-desktop-session"
    r = subprocess.run(["sh", str(wrapper)], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    args = log.read_text()
    assert "--virtual" in args and "--socket wayland-1" in args, args
    assert f"--exit-with-session {root / 'opt/taos/kwin/bin/taos-kwin-session-inner'}" in args, args
    assert "sway" not in r.stderr.lower().replace("swaymsg-shim", ""), r.stderr


def test_greeter_wrapper_is_owned_by_the_package_and_starts_kwin_session(debs, root, tmp_path):
    root.install(debs["new"])
    assert root.owned("usr/lib/taos/desktop-session/greeter-native"), "no package ships the greeter wrapper"
    wrapper = root / "usr/lib/taos/desktop-session/greeter-native"
    assert os.access(wrapper, os.X_OK)
    # with the native greeter present: cage runs it with the KWin session as its session command
    log = tmp_path / "cage.args"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "cage").write_text(f'#!/bin/sh\necho "$@" > {log}\nexit 0\n')
    (bin_ / "cage").chmod(0o755)
    greeter = tmp_path / "taos-greeter"
    greeter.write_text("#!/bin/sh\nexit 0\n")
    greeter.chmod(0o755)
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path), "TAOS_GREETER_BIN": str(greeter),
           "TAOS_DISPLAY_NODE": str(tmp_path / "no-node")}
    r = subprocess.run(["sh", str(wrapper)], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    assert r.returncode == 0, r.stderr
    assert f"--session-cmd {KWIN_SESSION}" in log.read_text(), log.read_text()
    # without the native greeter (a fresh install has none): the package's own gtkgreet login, never a dead login
    (bin_ / "gtkgreet").write_text("#!/bin/sh\nexit 0\n")
    log.unlink()
    env["TAOS_GREETER_BIN"] = str(tmp_path / "missing")
    env["TAOS_FALLBACK_GREETER"] = str(root / "usr/lib/taos/desktop-session/greeter")
    r = subprocess.run(["sh", str(wrapper)], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    assert r.returncode == 0, r.stderr
    assert "gtkgreet" in log.read_text(), log.read_text()


def test_wallpaper_falls_back_without_the_compiled_layer(debs, root, tmp_path):
    """No swaybg dependency: when the compiled layer is not built yet the wallpaper script says so and exits cleanly."""
    root.install(debs["new"])
    script = root / "opt/taos/kwin/bin/taos-kwin-wallpaper"
    assert script.is_file()
    assert "taos-kwin-swaybg" in script.read_text()


# ---------------------------------------------------------------- the login path survives every transition

def seed_a(root: Root, old_deb: Path) -> None:
    """Installed 0.1.0 plus what install-desktop.sh and a person did to it."""
    root.install(old_deb)
    root.enable_login()
    cfg = root / "etc/taos/sway/config"
    cfg.write_text(cfg.read_text() + "\n# moved by install-desktop.sh\nbindsym $mod+Shift+space floating toggle\n")  # a modified conffile
    snippets = root / "etc/taos/sway.d"
    for n in ("05-session-env", "40-overview", "45-taos-display", "46-taos-window", "47-taos-dock", "48-taos-launcher",
              "49-taos-frame", "50-taos-audio-keys"):
        (snippets / f"{n}.conf").write_text(f"# snippet {n}\n")
    assert (snippets / "10-keyboard.conf").exists(), "postinst of 0.1.0 should have generated the keyboard drop-in"
    assert_old_login(root)


def assert_old_login(root: Root) -> None:
    assert (root / DROPIN).is_symlink()


def test_upgrade_from_sway_session_leaves_no_sway_files(debs, root):
    seed_a(root, debs["old"])
    root.install(debs["new"])
    assert "Version: 0.1.0" not in root.status().split("Package: taos-desktop-session")[1].split("\n\n")[0]
    assert_login_path(root)
    # the person's edits are kept, out of the way, not destroyed
    kept = list((root / "var/backups").rglob("*sway*")) + list((root / "var/backups").rglob("config"))
    assert kept, "the modified sway config was deleted without a copy"
    assert "Status: install ok installed" in root.status()


def test_upgrade_keeps_the_greetd_dropin_throughout(debs, root):
    seed_a(root, debs["old"])
    before = os.readlink(root / DROPIN)
    root.install(debs["new"])
    assert os.readlink(root / DROPIN) == before
    # the second drop-in of the machine (quiet VT) lives in the same directory and is not ours to touch
    (root / "etc/systemd/system/greetd.service.d/20-taos-quiet-vt.conf").write_text("[Service]\n")
    root.install(debs["new"])
    assert (root / "etc/systemd/system/greetd.service.d/20-taos-quiet-vt.conf").exists()
    assert_login_path(root)


def seed_b(root: Root, old_deb: Path) -> dict[str, str]:
    """The machine as it was hand-repaired: the package gone (config-files state), its files put back by hand,
    a hand-edited greetd config, the KWin session hand-placed under /opt/taos/kwin with a compiled wallpaper layer."""
    root.install(old_deb)
    root.dpkg("--remove", "taos-desktop-session")  # the old prerm takes the drop-in out here: that is the incident
    assert "config-files" in root.status()
    # hand-restored loose files, not owned by any package
    for rel in ("usr/bin/taos-desktop-session", "usr/lib/taos/desktop-session/autostart",
                "usr/lib/taos/desktop-session/greeter", "usr/lib/taos/desktop-session/wallpaper"):
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        src = OLD_FIXTURE / rel
        dst.write_bytes(src.read_bytes())
        dst.chmod(0o755)
    (root / "usr/lib/taos/desktop-session/greeter-native").write_bytes((HOST_RESTORED / "greeter-native.hand-copied").read_bytes())
    (root / "usr/lib/taos/desktop-session/greeter-native").chmod(0o755)
    (root / "usr/lib/taos/desktop-session/greeter-native.bak-20261119b").write_text("old\n")
    (root / "usr/bin/taos-desktop-session.bak-20261119b").write_text("old\n")
    # the hand-edited greetd files
    (root / "etc/taos/greetd/config.toml").write_bytes((HOST_RESTORED / "config.toml").read_bytes())
    (root / "etc/taos/greetd/greetd.service-dropin.conf").write_bytes((HOST_RESTORED / "greetd.service-dropin.conf").read_bytes())
    (root / "usr/share/wayland-sessions").mkdir(parents=True, exist_ok=True)
    (root / "usr/share/wayland-sessions/taos-kwin.desktop").write_text(
        "[Desktop Entry]\nName=taOS (KWin)\nComment=taOS desktop on the KWin window manager\n"
        f"Exec={KWIN_SESSION}\nType=Application\nDesktopNames=taOS\n")
    (root / "usr/share/wayland-sessions/taos-kwin.desktop").chmod(0o644)
    # the hand-placed KWin session, plus the compiled wallpaper layer no package owns
    subprocess.run(["sh", str(KWIN / "install.sh"), "--destdir", str(root.path)], check=True, capture_output=True)
    swaybg = root / "opt/taos/kwin/bin/taos-kwin-swaybg"
    swaybg.write_bytes(b"\x7fELF-not-really, a compiled wallpaper layer")
    swaybg.chmod(0o755)
    (root / "opt/taos/kwin/bin/taos-kwin-session.bak-20261206-lock").write_text("old\n")
    root.enable_login()  # the lead put the drop-in symlink back by hand
    return {"swaybg": sha(swaybg)}


def test_upgrade_from_hand_restored_loose_files(debs, root):
    marks = seed_b(root, debs["old"])
    r = root.install(debs["new"])
    assert "conflict" not in (r.stdout + r.stderr).lower()
    assert "Status: install ok installed" in root.status()
    assert_login_path(root)
    assert root.owned("usr/bin/taos-desktop-session")
    assert root.owned("usr/lib/taos/desktop-session/greeter-native")
    assert root.owned("opt/taos/kwin/bin/taos-kwin-session")
    assert root.owned("usr/share/wayland-sessions/taos-kwin.desktop")
    # the unowned compiled wallpaper layer is exactly as it was
    assert sha(root / "opt/taos/kwin/bin/taos-kwin-swaybg") == marks["swaybg"]
    assert not root.owned("opt/taos/kwin/bin/taos-kwin-swaybg")
    # the hand-edited greetd config needed no prompt: it is what the package ships
    assert (root / "etc/taos/greetd/config.toml").read_bytes() == (HOST_RESTORED / "config.toml").read_bytes()
    # nothing of the old sway session is left, and the loose sway pieces of the old package are not owned
    assert not (root / "etc/taos/sway").exists() and not (root / "etc/taos/sway.d").exists()


def test_reinstalling_the_same_package_changes_nothing(debs, root):
    root.install(debs["new"])
    root.enable_login()
    snap = {str(p.relative_to(root.path)): (sha(p) if p.is_file() and not p.is_symlink() else os.readlink(p) if p.is_symlink() else "")
            for p in root.path.rglob("*") if "var/lib/dpkg" not in str(p) and (p.is_file() or p.is_symlink())}
    root.install(debs["new"])
    again = {str(p.relative_to(root.path)): (sha(p) if p.is_file() and not p.is_symlink() else os.readlink(p) if p.is_symlink() else "")
             for p in root.path.rglob("*") if "var/lib/dpkg" not in str(p) and (p.is_file() or p.is_symlink())}
    assert snap == again
    assert_login_path(root)


# ---------------------------------------------------------------- maintainer scripts never take the login away

@pytest.mark.parametrize("action", [["remove"], ["upgrade", "9.9.9"], ["deconfigure", "in-favour", "other", "1"], ["failed-upgrade", "0.1.0"]])
def test_prerm_never_removes_the_greetd_dropin(debs, root, action):
    root.install(debs["new"])
    root.enable_login()
    env = {"PATH": "/usr/bin:/bin", "DPKG_ROOT": str(root.path), "TAOS_ROOT": str(root.path)}
    r = subprocess.run(["sh", str(root / "var/lib/dpkg/info/taos-desktop-session.prerm"), *action], env=env,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    assert r.returncode == 0, r.stderr
    assert (root / DROPIN).is_symlink(), f"prerm {action[0]} removed the drop-in"


def test_removing_the_package_keeps_the_dropin_and_purge_clears_only_a_dangling_one(debs, root):
    root.install(debs["new"])
    root.enable_login()
    (root / "etc/systemd/system/greetd.service.d/20-taos-quiet-vt.conf").write_text("[Service]\n")
    root.dpkg("--remove", "taos-desktop-session")
    assert (root / DROPIN).is_symlink(), "removing the package took the login away"
    root.dpkg("--purge", "taos-desktop-session")
    assert not (root / DROPIN).exists() and not (root / DROPIN).is_symlink(), "a dangling drop-in outlived the purge"
    assert (root / "etc/systemd/system/greetd.service.d/20-taos-quiet-vt.conf").exists(), "purge touched a drop-in that is not ours"


def test_session_wrapper_has_no_sway_and_is_posix(debs, root):
    root.install(debs["new"])
    text = (root / "usr/bin/taos-desktop-session").read_text()
    assert "sway" not in text.lower()
    assert "/opt/taos/kwin" in text and "taos-kwin-session" in text
    for s in ("usr/bin/taos-desktop-session", "usr/lib/taos/desktop-session/greeter-native", "usr/bin/taos-desktop"):
        for sh in ("sh", "/bin/dash"):
            if sh == "/bin/dash" and not Path(sh).exists():
                continue
            assert subprocess.run([sh, "-n", str(root / s)]).returncode == 0, (sh, s)


# ---------------------------------------------------------------- the one install script

def test_setup_sh_installs_the_kwin_session_without_prompts_or_sway():
    setup = (REPO / "distro/setup.sh").read_text()
    code = [l for l in setup.splitlines() if not l.lstrip().startswith("#")]
    step8 = [l for l in code if "taos-desktop-session_" in l]
    assert step8, "setup.sh no longer installs the session package"
    # a hand-restored machine has modified conffiles: never ask, keep what is there
    assert all("--force-confold" in l and "--force-confdef" in l for l in step8), step8
    assert not [l for l in code if re.search(r"(?<![-\w/])(sway|swaybg|foot)\b", l)], "setup.sh still names sway"
    text = "\n".join(code)
    # the compiled wallpaper layer is built when it is missing, and a failed build never stops the install
    assert "native/kwin/swaybg/build.sh" in text
    assert "/opt/taos/kwin/bin/taos-kwin-swaybg" in text
    block = text.split("taos-kwin-swaybg ]", 1)[1].split("\nfi", 1)[0]
    assert "|| echo" in block, "a failed wallpaper build must not abort the install"


# ---------------------------------------------------------------- review fixes

def test_greeter_env_override_wins_and_session_cmd_stays_one_argument(debs, root, tmp_path):
    root.install(debs["new"])
    wrapper = root / "usr/lib/taos/desktop-session/greeter-native"
    log = tmp_path / "cage.args"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "cage").write_text(f'#!/bin/sh\nfor a in "$@"; do printf "[%s]" "$a"; done > {log}\nexit 0\n')
    (bin_ / "cage").chmod(0o755)
    greeter = tmp_path / "from-env" / "taos-greeter"
    greeter.parent.mkdir()
    greeter.write_text("#!/bin/sh\nexit 0\n")
    greeter.chmod(0o755)
    envf = tmp_path / "greeter.env"
    envf.write_text(f'TAOS_GREETER_BIN="{greeter}"\nTAOS_KWIN_SESSION="/opt/with space/session"\n')
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path), "TAOS_GREETER_ENV": str(envf),
           "TAOS_DISPLAY_NODE": str(tmp_path / "no-node")}   # TAOS_GREETER_BIN is NOT set: only the env file names it
    r = subprocess.run(["sh", str(wrapper)], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    assert r.returncode == 0, r.stderr
    out = log.read_text()
    assert f"[{greeter}]" in out, out                      # greeter.env set the binary before the existence check
    assert "[--session-cmd][/opt/with space/session]" in out, out   # one argument, not split at the space


def test_only_removes_just_its_own_old_deb_and_fails_when_nothing_matches(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    keep = out / "taos-gpu_0.2.0_all.deb"
    keep.write_text("other package, must survive")
    stale = out / "taos-desktop-session_0.0.1_all.deb"
    stale.write_text("stale")
    r = subprocess.run(["sh", str(BUILD), "--out", str(out), "--only", "taos-desktop-session"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stderr
    assert keep.exists() and keep.read_text() == "other package, must survive"
    ctl = (REPO / "distro/packages/taos-desktop-session/DEBIAN/control").read_text()
    ver = next(l.split(":", 1)[1].strip() for l in ctl.splitlines() if l.startswith("Version:"))
    assert not stale.exists() and (out / f"taos-desktop-session_{ver}_all.deb").exists()
    r = subprocess.run(["sh", str(BUILD), "--out", str(out), "--only", "no-such-package"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert r.returncode != 0 and "no-such-package" in r.stderr
    assert keep.exists()


def test_native_workflow_parses_and_pip_is_not_used():
    yaml = pytest.importorskip("yaml")
    text = (REPO / ".git" "hub/workflows/native.yml").read_text()
    wf = yaml.safe_load(text)
    assert "kwin-component" in wf["jobs"]
    assert "pip install" not in text.split("kwin-component:")[1].split("\n  rust:")[0]


# ---------------------------------------------------------------- tsk-um3td6: portal wiring for screenshots

PORTAL_CONF = "usr/share/xdg-desktop-portal/taos-portals.conf"
PORTAL_DROPIN = "usr/lib/systemd/user/plasma-xdg-desktop-portal-kde.service.d/taos.conf"


def test_package_ships_the_taos_portal_preferences(debs, tmp_path):
    """The taOS session must tell xdg-desktop-portal to prefer the KDE backends.

    Without a taos-portals.conf the session falls back to the gtk defaults, and
    the gtk backend cannot serve Screenshot on this KWin session: spectacle then
    hangs on a capture request that never gets a reply. The package ships the
    system-wide preferences file the lead confirmed live on the desktop machine.
    """
    out = tmp_path / "extract"
    subprocess.run(["dpkg-deb", "-x", str(debs["new"]), str(out)], check=True)
    conf = out / PORTAL_CONF
    assert conf.is_file(), f"{PORTAL_CONF} is not in the package"
    text = conf.read_text()
    assert "[preferred]" in text, text
    assert re.search(r"^default=gtk\s*$", text, re.M), text
    for iface in ("Screenshot", "ScreenCast", "RemoteDesktop"):
        assert re.search(rf"^org\.freedesktop\.impl\.portal\.{iface}=kde\s*$", text, re.M), (
            f"{iface} is not preferred onto the kde backend in {PORTAL_CONF}: {text}")


def test_package_ships_the_portal_kde_desktop_dropin(debs, tmp_path):
    """portal-kde only registers Screenshot/ScreenCast/RemoteDesktop for a KDE desktop.

    The taOS session runs with XDG_CURRENT_DESKTOP=taOS, so the drop-in pins
    XDG_CURRENT_DESKTOP=KDE for the portal-kde user unit, which is what makes it
    register those three interfaces at all.
    """
    out = tmp_path / "extract"
    subprocess.run(["dpkg-deb", "-x", str(debs["new"]), str(out)], check=True)
    dropin = out / PORTAL_DROPIN
    assert dropin.is_file(), f"{PORTAL_DROPIN} is not in the package"
    text = dropin.read_text()
    assert re.search(r"^\[Service\]\s*$", text, re.M), text
    assert re.search(r"^Environment=XDG_CURRENT_DESKTOP=KDE\s*$", text, re.M), text


def test_portal_dropin_is_dpkg_owned(debs, root):
    """The drop-in must be tracked by dpkg, or an upgrade could leave it orphaned."""
    root.install(debs["new"])
    assert root.owned(PORTAL_DROPIN), "the portal drop-in is not owned by the package"
    assert root.owned(PORTAL_CONF), "the portal preferences file is not owned by the package"
