"""The native bundle must carry, or the installer must require, every library its programs need.

Real caller: native/install-desktop.sh with small compiled binaries that link a stand-in Qt under a
build prefix, the way CI's do; then native/ci/check-bundle-libs.py on what it installed.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
NATIVE = REPO / "native"
CHECK = NATIVE / "ci" / "check-bundle-libs.py"
LIST = NATIVE / "ci" / "runtime-libs.list"
CONTROL = REPO / "distro" / "packages" / "taos-desktop-session" / "DEBIAN" / "control"

PIECES = "taos-bar taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-notifyd taos-pilld taos-appgroups"
APPS = ("taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages "
        "taos-projects")

needs_toolchain = pytest.mark.skipif(
    not all(shutil.which(t) for t in ("cc", "cmake", "patchelf", "readelf", "ldd")),
    reason="needs cc, cmake, patchelf, readelf and ldd",
)


def cc(out, source, *flags):
    out.parent.mkdir(parents=True, exist_ok=True)
    src = out.parent / (out.name + ".c")
    src.write_text(source)
    subprocess.run(["cc", str(src), "-o", str(out), *flags], check=True)
    src.unlink()


def library(path, symbol, *flags):
    cc(path, f"int {symbol}(void) {{ return 0; }}\n", "-shared", "-fPIC", f"-Wl,-soname,{path.name}", *flags)


def check(target):
    return subprocess.run([sys.executable, str(CHECK), str(target)], capture_output=True, text=True)


@pytest.fixture
def build(tmp_path):
    """A build prefix whose RUNPATH is long, as CI's is, holding a stand-in Qt, LayerShellQt and libtaosqt."""
    prefix = tmp_path / "a-build-prefix-as-long-as-the-one-on-the-runner" / "gcc_64"
    lib = prefix / "lib"
    rpath = f"-Wl,--enable-new-dtags,-rpath,{lib}"
    library(lib / "libQt6Core.so.6", "qtcore", rpath)
    library(lib / "libLayerShellQtInterface.so.6", "layershell", rpath)
    library(lib / "libtaosqt.so.0", "taosqt", rpath)
    for plugin in ("platforms/libqwayland.so", "wayland-shell-integration/liblayer-shell.so", "sqldrivers/libqsqlite.so"):
        library(prefix / "plugins" / plugin, "plugin", rpath)
    for module in ("Controls", "Layouts", "Window", "Shapes"):
        (prefix / "qml" / "QtQuick" / module).mkdir(parents=True)
    (prefix / "qml" / "QtQml").mkdir(parents=True)
    links = [f"-L{lib}", "-l:libQt6Core.so.6", "-l:libLayerShellQtInterface.so.6", rpath]
    program, app = tmp_path / "program", tmp_path / "app"  # a shell piece, and an app (which also links libtaosqt)
    calls = "int qtcore(void); int layershell(void);\n"
    cc(program, calls + "int main(void) { return qtcore() + layershell(); }\n", *links)
    cc(app, calls + "int taosqt(void);\nint main(void) { return taosqt() + qtcore() + layershell(); }\n",
       f"-L{lib}", "-l:libtaosqt.so.0", *links)
    for directory, names, binary in (("shell", PIECES, program), ("apps", APPS, app)):
        (tmp_path / directory).mkdir()
        for name in names.split():
            shutil.copy(binary, tmp_path / directory / name)
    plugin_bin = tmp_path / "shell" / "plugin-packages" / "org.example.demo" / "bin"
    plugin_bin.mkdir(parents=True)
    (plugin_bin.parent / "manifest.json").write_text('{"schemaVersion":1}\n')
    shutil.copy(program, plugin_bin / "engine")
    (tmp_path / "root" / "usr" / "bin").mkdir(parents=True)
    spectacle = tmp_path / "root" / "usr" / "bin" / "spectacle"
    spectacle.write_text("#!/bin/sh\nexit 0\n")
    spectacle.chmod(0o755)
    return tmp_path


@needs_toolchain
def test_installed_root_carries_libtaosqt_and_every_library_resolves(build):
    root = build / "root"
    r = subprocess.run(
        ["sh", str(NATIVE / "install-desktop.sh"), "--root", str(root),
         "--shell-build", str(build / "shell"), "--apps-build", str(build / "apps")],
        capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert (root / "opt/taos/apps/lib/libtaosqt.so.0").is_file(), r.stdout + r.stderr
    result = check(root)
    assert result.returncode == 0, result.stderr


@needs_toolchain
@pytest.mark.parametrize("breakage", ["missing", "build-tree-runpath"])
def test_check_fails_on_an_unresolved_library(tmp_path, breakage):
    root = tmp_path / "root"
    lib = tmp_path / "elsewhere"
    library(lib / "libnotpacked.so.1", "gone")
    runpath = "$ORIGIN/../lib" if breakage == "missing" else str(lib)
    cc(root / "opt/taos/apps/bin/app", "int gone(void); int main(void) { return gone(); }\n",
       f"-L{lib}", "-l:libnotpacked.so.1", f"-Wl,--enable-new-dtags,-rpath,{runpath}")
    result = check(root)
    assert result.returncode == 1
    assert "libnotpacked.so.1 => not found" in result.stderr
    assert ("RUNPATH leaves the bundle" in result.stderr) == (breakage == "build-tree-runpath")


@needs_toolchain
def test_check_fails_when_there_is_nothing_to_check(tmp_path):
    assert check(tmp_path).returncode == 1


def test_installer_requires_every_listed_package():
    listed = {line.split("#")[0].split()[1] for line in LIST.read_text().splitlines() if line.split("#")[0].split()}
    depends = next(line for line in CONTROL.read_text().splitlines() if line.startswith("Depends:"))
    required = {entry.split()[0] for entry in depends[len("Depends:"):].split(",")}
    assert listed - required == set()


# What the session package has required since before the updater learned to work with nobody signed in.
REQUIRED = set("""libc6 libgcc-s1 libstdc++6 libbrotli1 libdbus-1-3 libegl1 libfontconfig1 libfreetype6 libgl1 libglx0
    libopengl0 libglib2.0-0t64 libgssapi-krb5-2 liblzma5 libpulse0 libssl3t64 libuuid1 libwayland-client0
    libwayland-cursor0 libwayland-egl1 libx11-6 libxapian30 libxkbcommon0 zlib1g libzstd1""".split())


def test_no_new_package_is_required():
    """An installed desktop starts the new programs before it installs the new session package: a library only that
    package would bring refuses the update there. Carry it with bundle-distro-libs.sh instead."""
    listed = {line.split("#")[0].split()[1] for line in LIST.read_text().splitlines() if line.split("#")[0].split()}
    assert listed - REQUIRED == set()


def test_the_bundle_job_carries_libyaml():
    text = (REPO / ".github" / "workflows" / "native.yml").read_text()
    call = text.split("sh native/ci/bundle-distro-libs.sh")[1].split("sh native/install-desktop.sh")[0]
    assert "libyaml-0.so.2" in call
    assert "libyaml)" in (NATIVE / "ci" / "bundle-distro-libs.sh").read_text()


def test_bundle_job_checks_before_anything_is_published():
    text = (REPO / ".github" / "workflows" / "native.yml").read_text()
    bundle = text.split("\n  native-bundle:")[1].split("\n  native-bundle-publish:")[0]
    assert "native/ci/check-bundle-libs.py" in bundle
    assert "gh release" not in bundle
    assert "PUBLISH_DRY_RUN=1 sh native/ci/publish-native-bundle.sh" in bundle
    assert "bundle/sources/*" in bundle
    publish = text.split("\n  native-bundle-publish:")[1]
    assert "needs: native-bundle" in publish and "refs/heads/native" in publish
    assert "native/ci/publish-native-bundle.sh" in publish
