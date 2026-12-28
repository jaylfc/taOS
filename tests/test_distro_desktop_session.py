"""taos-desktop-session package: tree lint, session entry point, wallpaper helper, greeter, taos-desktop."""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PKG = REPO / "distro" / "packages" / "taos-desktop-session"
SESSION = PKG / "usr/bin/taos-desktop-session"
DESKTOP = PKG / "usr/bin/taos-desktop"
LIB = PKG / "usr/lib/taos/desktop-session"
GREETER = LIB / "greeter"
GREETD = PKG / "etc/taos/greetd/config.toml"
CSS = PKG / "etc/taos/greetd/gtkgreet.css"
DROPIN = PKG / "etc/taos/greetd/greetd.service-dropin.conf"
POSTINST = PKG / "DEBIAN/postinst"
SESSION_FILE = REPO / "native/kwin/session/taos-kwin.desktop"
SHELLS = ["sh"] + (["/bin/dash"] if Path("/bin/dash").exists() else [])
SCRIPTS = [SESSION, DESKTOP, GREETER, PKG / "stage.sh",
           PKG / "DEBIAN/preinst", PKG / "DEBIAN/postinst", PKG / "DEBIAN/prerm", PKG / "DEBIAN/postrm"]


def stub(bindir: Path, name: str, body: str) -> Path:
    bindir.mkdir(parents=True, exist_ok=True)
    p = bindir / name
    p.write_text("#!/bin/sh\n" + body)
    p.chmod(0o755)
    return p


@pytest.fixture
def box(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "run").mkdir()
    return {"tmp": tmp_path, "bin": tmp_path / "bin", "home": home, "run": tmp_path / "run",
            "log": tmp_path / "log"}


def env_for(box, **extra):
    e = {"PATH": f"{box['bin']}:/usr/bin:/bin", "HOME": str(box["home"]),
         "XDG_RUNTIME_DIR": str(box["run"]), "TAOS_SESSION_NO_JOURNAL": "1",
         "TAOS_DISPLAY_NODE": str(box["tmp"] / "no-such-node"),
         "TAOS_COMPOSITOR": str(box["tmp"] / "no-such-compositor")}
    e.update(extra)
    return e


def run(script, box, *args, shell="sh", **extra):
    return subprocess.run([shell, str(script), *args], env=env_for(box, **extra),
                          capture_output=True, text=True)


# ---------------------------------------------------------------- tree lint

def test_control_and_tree():
    ctl = (PKG / "DEBIAN/control").read_text()
    assert "Package: taos-desktop-session" in ctl and "Architecture: all" in ctl
    deps = [d.strip() for d in
            next(l for l in ctl.splitlines() if l.startswith("Depends:"))[8:].split(",")]
    assert "sway" not in " ".join(deps) and "foot" not in deps
    assert {"greetd", "cage", "xwayland", "kwin-wayland", "thunar", "taos-wallpapers", "taos-gpu"} <= set(deps)
    for s in SCRIPTS:
        assert os.access(s, os.X_OK), f"{s} not executable"
    for conf in (PKG / "DEBIAN/conffiles").read_text().split():
        assert (PKG / conf.lstrip("/")).is_file(), conf
    assert not [p for p in PKG.rglob("*") if p.is_file() and chr(0x2014) in p.read_text(errors="ignore")]


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_scripts_parse(script):
    for sh in SHELLS:
        r = subprocess.run([sh, "-n", str(script)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    assert script.read_text().startswith("#!/bin/sh\n")


def test_no_forbidden_calls():
    text = "".join(p.read_text() for p in SCRIPTS)
    assert "pkill" not in text and "killall" not in text
    assert "--unsupported-gpu" not in text
    runtime = "".join(p.read_text() for p in (SESSION, DESKTOP, GREETER))
    assert "swayidle" not in runtime and "swaybg" not in runtime


# ---------------------------------------------------------------- session



























# ---------------------------------------------------------------- greeter

def test_greeter_uses_display_gpu_and_cage(box):
    stub(box["bin"], "cage", f'echo "$@" > {box["log"]}.args\necho "$WLR_DRM_DEVICES" > {box["log"]}.wlr\n')
    real = box["tmp"] / "card0"
    real.write_text("")
    link = box["tmp"] / "taos-display"
    link.symlink_to(real)
    assert run(GREETER, box, TAOS_DISPLAY_NODE=str(link)).returncode == 0
    assert Path(f"{box['log']}.wlr").read_text().strip() == str(real)
    args = Path(f"{box['log']}.args").read_text()
    assert args.startswith("-s -d -- gtkgreet") and "/etc/taos/greetd/gtkgreet.css" in args
    assert "-l" not in args.split()
    r = run(GREETER, box)
    assert r.returncode == 0 and Path(f"{box['log']}.wlr").read_text().strip() == ""


def test_greeter_config_and_session_files():
    cfg = tomllib.loads(GREETD.read_text())
    assert cfg["terminal"]["vt"] == 7
    assert cfg["default_session"]["command"] == "/usr/lib/taos/desktop-session/greeter-native"
    assert cfg["default_session"]["user"] == "_greetd"
    assert "--config /etc/taos/greetd/config.toml" in DROPIN.read_text()
    assert (PKG / "etc/greetd/environments").read_text().split() == ["taos-desktop-session"]
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read_string(SESSION_FILE.read_text())
    de = cp["Desktop Entry"]
    assert (de["Name"], de["Exec"], de["Type"], de["DesktopNames"]) == \
        ("taOS (KWin)", "/opt/taos/kwin/bin/taos-kwin-session", "Application", "taOS")


def test_css_has_fallback_and_parses():
    css = CSS.read_text()
    assert "background-color: #141415" in css and "/usr/share/taos/wallpapers/neural/dark-3840x2160.jpg" in css
    assert "border-radius: 16px" in css and "backdrop-filter" not in css
    assert css.count("{") == css.count("}")
    gi = pytest.importorskip("gi", reason="PyGObject not available")
    try:
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
    except (ValueError, ImportError):
        pytest.skip("GTK 3 typelib not available")
    errors = []
    prov = Gtk.CssProvider()
    prov.connect("parsing-error", lambda p, sec, err: errors.append(err.message))
    prov.load_from_path(str(CSS))
    # A missing wallpaper file is the only error allowed (the solid colour remains).
    assert [e for e in errors if "wallpapers" not in e and "Failed to import" not in e
            and "load" not in e.lower()] == [], errors


# ---------------------------------------------------------------- autostart



# ---------------------------------------------------------------- wallpaper

OUTPUTS = """[
  {
    "name": "DP-1",
    "make": "Dell, Inc.",
    "active": true,
    "current_mode": {
      "width": 1920,
      "height": 1080,
      "refresh": 60000
    },
    "modes": [
      {
        "width": 3840,
        "height": 2160,
        "refresh": 30000
      }
    ],
    "rect": {"x": 0, "y": 0, "width": 1920, "height": 1080}
  },
  {
    "name": "HDMI-A-1",
    "active": true,
    "current_mode": {
      "width": 1080,
      "height": 2400
    }
  },
  {
    "name": "eDP-1",
    "active": false,
    "current_mode": {
      "width": 800,
      "height": 600
    }
  }
]
"""


def wall_env(box, outputs=OUTPUTS, known=("1920x1080", "1080x2400", "3840x2160"), fail_all=False,
             sway_bg=False):
    walls = box["tmp"] / "walls"
    walls.mkdir(exist_ok=True)
    for k in known:
        (walls / f"dark-{k}.jpg").write_text("")
    stub(box["bin"], "taos-wallpaper",
         'echo "$@" >> ' + f'{box["log"]}.tw\n'
         + ('exit 1\n' if fail_all else
            'while [ $# -gt 0 ]; do case "$1" in --size) s=$2; shift;; esac; shift; done\n'
            f'[ -e {walls}/dark-$s.jpg ] || exit 1\necho {walls}/dark-$s.jpg\n'))
    # get_outputs answers with the fixture; any other command is logged and,
    # unless sway_bg, refused (a compositor that does not take "output bg").
    stub(box["bin"], "swaymsg",
         'if [ "$1" = -r ] || [ "$1" = -t ]; then\n'
         f"cat <<'EOF'\n{outputs}EOF\nexit 0\nfi\n"
         f'echo "$@" >> {box["log"]}.sm\nexit {0 if sway_bg else 1}\n')
    stub(box["bin"], "swaybg", f'echo "$@" >> {box["log"]}.bg\n'
         "trap 'kill $!; exit 0' TERM\nsleep 30 &\nwait\n")
    return walls


def swaybg_calls(box):
    return sorted(Path(f"{box['log']}.bg").read_text().splitlines())


def stop_started(box):
    pf = box["run"] / "taos-swaybg.pids"
    for p in pf.read_text().split() if pf.exists() else []:
        try:
            os.kill(int(p), 15)
        except OSError:
            pass














# ---------------------------------------------------------------- sway config





# ---------------------------------------------------------------- postinst and taos-desktop

def postinst(root: Path, op="configure"):
    return subprocess.run(["sh", str(POSTINST), op], env={"PATH": os.environ["PATH"], "TAOS_ROOT": str(root)},
                          capture_output=True, text=True)








def desktop(box, root, *args, uid="1000", shell="sh"):
    return subprocess.run(
        [shell, str(DESKTOP), *args],
        env=env_for(box, TAOS_ROOT=str(root), TAOS_DESKTOP_UID=uid), capture_output=True, text=True)


def systemctl_stub(box):
    stub(box["bin"], "systemctl",
         f'echo "$@" >> {box["log"]}.sc\n'
         'case "$1" in is-enabled) echo disabled; exit 1;; get-default) echo multi-user.target;; esac\nexit 0\n')


@pytest.mark.parametrize("shell", SHELLS)
def test_taos_desktop_status_without_root(box, shell):
    systemctl_stub(box)
    root = box["tmp"] / "root"
    (root / "etc/taos/greetd").mkdir(parents=True)
    (root / "etc/taos/greetd/config.toml").write_text(GREETD.read_text())
    r = desktop(box, root, "status", shell=shell)
    assert r.returncode == 0, r.stderr
    for needle in ("greetd: disabled", "default target: multi-user.target", "not active", "vt: 7",
                   "display gpu: none", "taos-shell-session missing"):
        assert needle in r.stdout, r.stdout


def test_taos_desktop_requires_root_and_never_starts(box):
    systemctl_stub(box)
    root = box["tmp"] / "root"
    for sub in ("enable", "disable"):
        r = desktop(box, root, sub)
        assert r.returncode == 1 and "sudo taos-desktop" in r.stderr
    assert not Path(f"{box['log']}.sc").exists()
    assert "systemctl start" not in DESKTOP.read_text().replace("systemctl start greetd", "")
    assert desktop(box, root, "bogus").returncode == 2


def test_taos_desktop_enable_disable_as_root(box):
    systemctl_stub(box)
    root = box["tmp"] / "root"
    (root / "usr/sbin").mkdir(parents=True)
    (root / "usr/sbin/greetd").write_text("")
    (root / "usr/sbin/greetd").chmod(0o755)
    (root / "etc/taos/greetd").mkdir(parents=True)
    (root / "etc/taos/greetd/config.toml").write_text(GREETD.read_text())
    r = desktop(box, root, "enable", uid="0")
    assert r.returncode == 0, r.stderr
    assert "systemctl start greetd" in r.stdout
    assert (root / "etc/systemd/system/greetd.service.d/10-taos.conf").is_symlink()
    calls = Path(f"{box['log']}.sc").read_text().splitlines()
    assert calls == ["enable greetd", "set-default graphical.target"]
    r = desktop(box, root, "disable", uid="0")
    assert r.returncode == 0
    assert not (root / "etc/systemd/system/greetd.service.d/10-taos.conf").exists()
    calls = Path(f"{box['log']}.sc").read_text().splitlines()[2:]
    assert calls == ["set-default multi-user.target", "disable greetd"]


def test_enable_rolls_back_dropin_when_greetd_enable_fails(box):
    stub(box["bin"], "systemctl", 'case "$1" in enable) exit 1;; esac\nexit 0\n')
    root = box["tmp"] / "root"
    (root / "usr/sbin").mkdir(parents=True)
    (root / "usr/sbin/greetd").write_text("")
    (root / "usr/sbin/greetd").chmod(0o755)
    (root / "etc/taos/greetd").mkdir(parents=True)
    (root / "etc/taos/greetd/config.toml").write_text(GREETD.read_text())
    r = desktop(box, root, "enable", uid="0")
    assert r.returncode == 1
    assert not (root / "etc/systemd/system/greetd.service.d/10-taos.conf").exists()


# ---------------------------------------------------------------- build and setup

def test_package_builds(tmp_path):
    if not shutil.which("dpkg-deb"):
        pytest.skip("dpkg-deb not available")
    deb = tmp_path / "t.deb"
    subprocess.run(["sh", str(REPO / "distro/build-debs.sh"), "--out", str(tmp_path / "debs"), "--only", "taos-desktop-session"],
                   check=True, capture_output=True)
    deb = next((tmp_path / "debs").glob("*.deb"))
    listing = subprocess.run(["dpkg-deb", "-c", str(deb)], capture_output=True, text=True, check=True).stdout
    for path in ("./usr/bin/taos-desktop-session", "./usr/bin/taos-desktop",
                 "./usr/lib/taos/desktop-session/greeter", "./usr/lib/taos/desktop-session/greeter-native",
                 "./etc/taos/greetd/config.toml", "./etc/taos/greetd/gtkgreet.css",
                 "./opt/taos/kwin/bin/taos-kwin-session", "./usr/share/wayland-sessions/taos-kwin.desktop",
                 "./usr/share/applications/taos-mimeapps.list"):
        assert path in listing, path
    assert "sway/config" not in listing and "wayland-sessions/taos.desktop" not in listing


def test_folder_default_is_thunar_and_respects_user_override(tmp_path):
    mimeapps = PKG / "usr/share/applications/taos-mimeapps.list"
    assert mimeapps.is_file()
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read_string(mimeapps.read_text())
    assert cp["Default Applications"]["inode/directory"] == "thunar.desktop"

    xdg_mime = shutil.which("xdg-mime")
    if not xdg_mime:
        pytest.skip("xdg-mime not available")

    apps = tmp_path / "share/applications"
    apps.mkdir(parents=True)
    for desktop_id, name in (
        ("org.kde.kate.desktop", "Kate"),
        ("thunar.desktop", "Thunar"),
        ("custom-fm.desktop", "Custom FM"),
    ):
        (apps / desktop_id).write_text(
            f"[Desktop Entry]\nType=Application\nName={name}\nExec=/bin/true %U\nMimeType=inode/directory;\n"
        )
    # Reproduce the unconfigured cache where Kate comes ahead of Thunar.
    (apps / "mimeinfo.cache").write_text("[MIME Cache]\ninode/directory=org.kde.kate.desktop;thunar.desktop;\n")
    shutil.copy2(mimeapps, apps / "taos-mimeapps.list")

    home = tmp_path / "home"
    cfg = tmp_path / "config"
    local_share = tmp_path / "local_share"
    for d in (home, cfg, local_share):
        d.mkdir()

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "XDG_CURRENT_DESKTOP": "taOS",
        "XDG_DATA_DIRS": str(tmp_path / "share"),
        "XDG_DATA_HOME": str(local_share),
        "XDG_CONFIG_HOME": str(cfg),
    }

    gio = shutil.which("gio")

    def assert_default(expected: str) -> None:
        r = subprocess.run([xdg_mime, "query", "default", "inode/directory"], env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == expected
        if gio:
            g = subprocess.run([gio, "mime", "inode/directory"], env=env, capture_output=True, text=True)
            assert g.returncode == 0, g.stderr
            first_line = g.stdout.splitlines()[0] if g.stdout.splitlines() else ""
            assert expected in first_line, g.stdout

    # 1. New user with no ~/.config/mimeapps.list gets Thunar, not Kate.
    assert_default("thunar.desktop")

    # 2. Existing user whose mimeapps.list does not set inode/directory still gets Thunar.
    (cfg / "mimeapps.list").write_text("[Default Applications]\ntext/plain=org.kde.kate.desktop\n")
    assert_default("thunar.desktop")

    # 3. User who explicitly chose another file manager keeps their choice.
    (cfg / "mimeapps.list").write_text("[Default Applications]\ninode/directory=custom-fm.desktop\n")
    assert_default("custom-fm.desktop")


def test_setup_sh_step8_never_enables():
    setup = (REPO / "distro/setup.sh").read_text()
    assert "taos-desktop-session_*_all.deb" in setup
    code = [l for l in setup.splitlines() if not l.lstrip().startswith(("#", "echo"))]
    assert not any("taos-desktop enable" in l for l in code)
    assert "optional last step" in setup


def test_lockscreen_qml_imports_are_covered_by_depends():
    """Every QML module imported by both desktop and mobile LockScreen.qml must be
    either provided by kscreenlocker/base QtQuick or explicitly listed in Depends."""
    control = (REPO / "distro/packages/taos-desktop-session/DEBIAN/control").read_text()
    dep_line = next(l for l in control.splitlines() if l.startswith("Depends:"))
    depends = {d.strip().split()[0] for d in dep_line.split(":", 1)[1].split(",") if d.strip()}

    # Modules guaranteed by kscreenlocker_greet / Qt6 Quick runtime itself.
    core_qml = {"QtCore", "QtQuick", "QtQuick.Controls", "QtQuick.Layouts", "QtQuick.Shapes", "QtQuick.Window"}
    # Extra QML modules that MUST be explicitly declared in taos-desktop-session Depends.
    module_to_pkg = {
        "Qt.labs.folderlistmodel": "qml6-module-qt-labs-folderlistmodel",
        "org.kde.kirigami": "qml6-module-org-kde-kirigami",
    }
    lock_files = [
        REPO / "native/kwin/lock/org.kde.plasma.desktop/contents/lockscreen/LockScreen.qml",
        REPO / "native/kwin/lock/mobile/org.taos.mobileshell/contents/lockscreen/LockScreen.qml",
    ]
    for qml in lock_files:
        for line in qml.read_text().splitlines():
            s = line.strip()
            if not s.startswith("import "):
                continue
            target = s.split()[1]
            if target.startswith('"'):  # local JS/QML file import (e.g. "icons.js")
                continue
            if target in core_qml:
                continue
            pkg = module_to_pkg.get(target)
            assert pkg is not None, f"{qml.name} imports unmapped QML module {target!r}; map it and add to Depends"
            assert pkg in depends, f"{qml.name} imports {target!r} which requires {pkg!r} in taos-desktop-session Depends"
