# SPDX-License-Identifier: AGPL-3.0-or-later
"""A private desktop made of real processes: the real supervisor script, the real scripts of the session, and small
programs standing in for the compiled pieces. Nothing here reaches the desktop of the machine the tests run on: the
root, the home and the runtime folder are private, and every tool a script calls is a stand-in found first."""
import importlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

NATIVE = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).parent / "fixtures/updater-d621bf0"
SUPERVISOR = NATIVE / "shell/taos-shell-session"
HOST = NATIVE / "shell/piecehost/taos-piece-host.c"
WALLPAPER, HOOK = "taos-kwin-wallpaper", "taos-window-session-hook"
IDLE_C = "#include <unistd.h>\nint main(void) { for (;;) pause(); }\n"
# what the scripts call: answered here, so neither KWin nor the settings of the person running the tests is asked
TOOLS = {
    "taos-theme": """[ "$1" = get ] && echo '{"variant":"dark","mode":"dark","wallpaper":"","wallpaperFile":""}'; exit 0""",
    "taos-wallpaper": "exit 1", "kscreen-doctor": "exit 1", "gsettings": "exit 0", "notify-send": "exit 0",
}


def updater_d621bf0():
    """restart.py and config.py as published in d621bf0, under a name of their own."""
    name = "updater_d621bf0"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, FIXTURE / "__init__.py",
                                                      submodule_search_locations=[str(FIXTURE)])
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return importlib.import_module(f"{name}.restart")


def script(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def compiled(source: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O1", "-x", "c", "-", "-o", str(path)],
                   input=source.encode(), check=True)
    return path


def build(folder: Path) -> tuple:
    """(taos-piece-host, a program that waits), built once for a test run."""
    return compiled(HOST.read_text(), folder / "taos-piece-host"), compiled(IDLE_C, folder / "idle")


def listed(profile: Path) -> list:
    return re.findall(r'^TAOS_SHELL_COMPONENTS="([^"]*)"', profile.read_text(), re.M)[-1].split()


def script_pieces() -> dict:
    """The pieces that are scripts, by name: those of the KWin component, and the one install-desktop.sh copies."""
    rows = (line.split("\t") for line in (NATIVE / "kwin/layout.tsv").read_text().splitlines())
    found = {Path(row[3]).name: NATIVE / "kwin" / row[2] for row in rows if row[0] == "f" and row[3].startswith("bin/")}
    return {**found, HOOK: NATIVE / "shell/window/session" / HOOK}


def waiting(source: Path) -> str:
    """The first line of a script, so the same interpreter is started the same way, and a body that only waits."""
    first = source.read_text().splitlines()[0]
    return f"{first}\n" + ("import time\ntime.sleep(600)\n" if "python" in first else "while :; do sleep 1; done\n")


def status_of(pid: int) -> str | None:
    try:
        return re.search(r"^State:\s+(\S)", Path(f"/proc/{pid}/status").read_text(), re.M).group(1)
    except OSError:
        return None


def gone(pid: int, seconds: float = 8) -> bool:
    return until(lambda: status_of(pid) in (None, "Z", "X"), seconds)


def until(condition, seconds: float = 10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := condition():
            return found
        time.sleep(0.05)
    return condition()


def children(pid: int) -> list:
    out = []
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            if int(stat.read_text().rpartition(")")[2].split()[1]) == pid:
                out.append(int(stat.parent.name))
        except OSError:
            continue
    return out


class Desktop:
    """/opt/taos and a signed-in session under cfg.root."""

    def __init__(self, cfg, tmp: Path, built: tuple):
        self.cfg, self.tmp, (self.host, self.idle) = cfg, tmp, built
        self.uid, self.kwin, self.started = os.getuid(), cfg.opt / "kwin", False
        cfg.proc_dir = Path("/proc")
        self.runtime = cfg.root / f"run/user/{self.uid}"
        self.runtime.mkdir(parents=True, mode=0o700)
        for name, body in TOOLS.items():
            script(tmp / "tools" / name, f"#!/bin/sh\n{body}\n")
        (tmp / "home").mkdir()
        self.env = {
            "PATH": f"{self.kwin}/session-bin:{tmp}/tools:/usr/bin:/bin", "HOME": str(tmp / "home"),
            "XDG_RUNTIME_DIR": str(self.runtime), "TAOS_SHELL_ENV_FILE": "/dev/null",
            "TAOS_SHELL_BIN_DIR": str(cfg.opt / "shell/bin"), "TAOS_QT_LINK": str(cfg.opt / "qt"),
            "TAOS_SHELL_NO_SSO": "1", "TAOS_SHELL_NO_PLUGINS": "1", "TAOS_SHELL_NO_AGENT": "1",
            "TAOS_SHELL_NO_FIRST_RUN": "1", "TAOS_SHELL_NOTIFY_CMD": "true",
            "TAOS_SHELL_ARGS_TAOS_KWIN_BRIDGE": "daemon", "TAOS_SHELL_ARGS_TAOS_POWER": "daemon",
            "TAOS_SHELL_ARGS_TAOS_WINDOW_SESSION_HOOK": "watch",
        }

    def programs(self, base: Path, names: list, host: bool) -> None:
        """The part of a version folder that matters here: <base>/shell/bin, with the pieces of `names` that lie there."""
        (base / "shell/bin").mkdir(parents=True)
        for name in names:
            if name != HOOK and name in script_pieces():
                continue                      # in /opt/taos/kwin, from the session package
            target = base / "shell/bin" / name
            shutil.copy(NATIVE / "shell/window/session" / HOOK if name == HOOK else self.idle, target)
            target.chmod(0o755)
        if host:
            shutil.copy(self.host, base / "shell/bin/taos-piece-host")
        (base / "qt").mkdir()

    def session_files(self, wallpaper: Path) -> None:
        """What the session package installs, through the real install.sh. The bridge and taos-power need a KWin to
        talk to: they keep their first line and only wait."""
        subprocess.run(["sh", str(NATIVE / "kwin/install.sh"), "--destdir", str(self.cfg.root)], check=True,
                       stdout=subprocess.DEVNULL)
        for name in ("taos-kwin-bridge", "taos-power"):
            script(self.kwin / "bin" / name, waiting(script_pieces()[name]))
        script(self.kwin / "bin" / WALLPAPER, wallpaper.read_text())
        if not (self.kwin / "bin/taos-kwin-swaybg").exists():
            shutil.copy(self.idle, self.kwin / "bin/taos-kwin-swaybg")    # built on the computer, in no package

    def start(self, names: list) -> None:
        self.env["TAOS_SHELL_COMPONENTS"] = " ".join(names)
        with open(self.tmp / "session.log", "a") as log:      # not a pipe: the supervisors keep it open
            subprocess.run(["sh", str(SUPERVISOR), "start"], env=self.env, check=True, stdout=log, stderr=log,
                           timeout=30)
        self.started = True

    def stop(self) -> None:
        if self.started:
            subprocess.run(["sh", str(SUPERVISOR), "stop"], env=self.env, check=False, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=60)

    def pid(self, name: str) -> int | None:
        try:
            return int((self.runtime / "taos-shell" / f"{name}.pid").read_text())
        except (OSError, ValueError):
            return None

    def exe(self, name: str) -> str:
        return os.readlink(f"/proc/{self.pid(name)}/exe").removeprefix(str(self.cfg.root))
