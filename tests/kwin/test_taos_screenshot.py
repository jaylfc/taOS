"""taos-screenshot: Spectacle capture that wakes a DPMS-standby display first.

The real native/kwin/session/taos-screenshot script is driven with a private
PATH whose kscreen-doctor, spectacle, logger and sleep are stubs that record
every call to a calls directory. timeout is the real command. Each line of
TAOS_TEST_SHOW_LINES is one answer of `kscreen-doctor --dpms show`, "|" stands
between its monitors; the wording is that of libkscreen 6.3.4.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SESSION = REPO / "native" / "kwin" / "session"
SCRIPT = SESSION / "taos-screenshot"
BRIDGE = REPO / "native" / "kwin" / "bridge" / "taos-kwin-bridge"


def write_fake(bindir: Path, name: str, body: str) -> None:
    (bindir / name).write_text("#!/bin/sh\n" + body + "\nexit 0\n")
    (bindir / name).chmod(0o755)


def stub_bin(tmp_path: Path) -> tuple[Path, Path]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "calls"
    calls.mkdir()
    (bindir / "kscreen-doctor").write_text(
        "#!/bin/sh\n"
        'printf "kscreen-doctor %s\\n" "$*" >> "${TAOS_TEST_CALLS_DIR}/kscreen-doctor"\n'
        'case "$*" in\n'
        '    *"--dpms show"*)\n'
        '        idxf="${TAOS_TEST_CALLS_DIR}/.show-idx"\n'
        '        idx=$(( $(cat "$idxf" 2>/dev/null || echo 0) + 1 ))\n'
        '        printf "%s\\n" "$idx" > "$idxf"\n'
        '        line=$(printf "%s\\n" "${TAOS_TEST_SHOW_LINES}" | sed -n "${idx}p")\n'
        '        [ -n "$line" ] && printf "%s\\n" "$line" | tr "|" "\\n"\n'
        '        ;;\n'
        'esac\n'
        'exit "${TAOS_TEST_KSCREEN_EXIT:-0}"\n'
    )
    (bindir / "kscreen-doctor").chmod(0o755)
    write_fake(
        bindir,
        "spectacle",
        'printf "spectacle %s\\n" "$*" >> "${TAOS_TEST_CALLS_DIR}/spectacle"\n'
        'exit "${TAOS_TEST_SPECTACLE_EXIT:-0}"\n',
    )
    write_fake(
        bindir,
        "logger",
        'printf "logger %s\\n" "$*" >> "${TAOS_TEST_CALLS_DIR}/logger"\n',
    )
    write_fake(
        bindir,
        "sleep",
        'printf "sleep %s\\n" "$*" >> "${TAOS_TEST_CALLS_DIR}/sleep"\n',
    )
    return bindir, calls


def calls(calls_dir: Path, name: str) -> list[str]:
    p = calls_dir / name
    if not p.exists():
        return []
    return [line for line in p.read_text().splitlines() if line]


def run_script(
    tmp_path: Path,
    bindir: Path,
    calls_dir: Path,
    args: list[str],
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    runtime = tmp_path / "run"
    runtime.mkdir()
    env = {
        "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""),
        "XDG_RUNTIME_DIR": str(runtime),
        "TAOS_TEST_CALLS_DIR": str(calls_dir),
    }
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        ["sh", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60
    )


class TestTaosScreenshot:
    def test_display_on_no_on_no_off_spectacle_once(
        self, tmp_path: Path
    ) -> None:
        bindir, calls_dir = stub_bin(tmp_path)
        env = {"TAOS_TEST_SHOW_LINES": "dpms mode for screen eDP-1: on"}
        r = run_script(
            tmp_path,
            bindir,
            calls_dir,
            ["spectacle", "--background", "--nonotify", "--fullscreen"],
            env,
        )
        assert r.returncode == 0, r.stderr
        assert calls(calls_dir, "kscreen-doctor") == [
            "kscreen-doctor --dpms show"
        ]
        assert calls(calls_dir, "spectacle") == [
            "spectacle --background --nonotify --fullscreen"
        ]
        assert calls(calls_dir, "logger") == []
        assert calls(calls_dir, "sleep") == []

    def test_display_off_order_show_on_show_spectacle_off(
        self, tmp_path: Path
    ) -> None:
        bindir, calls_dir = stub_bin(tmp_path)
        env = {
            "TAOS_TEST_SHOW_LINES": "dpms mode for screen eDP-1: off\ndpms mode for screen eDP-1: on\ndpms mode for screen eDP-1: on"
        }
        r = run_script(
            tmp_path,
            bindir,
            calls_dir,
            ["spectacle", "--background", "--nonotify", "--fullscreen"],
            env,
        )
        assert r.returncode == 0, r.stderr
        assert calls(calls_dir, "kscreen-doctor") == [
            "kscreen-doctor --dpms show",
            "kscreen-doctor --dpms on",
            "kscreen-doctor --dpms show",
            "kscreen-doctor --dpms show",
            "kscreen-doctor --dpms off",
        ]
        assert calls(calls_dir, "spectacle") == [
            "spectacle --background --nonotify --fullscreen"
        ]
        assert calls(calls_dir, "logger") == []

    def test_off_and_capture_fails_off_still_last_exit_kept_one_logger(
        self, tmp_path: Path
    ) -> None:
        bindir, calls_dir = stub_bin(tmp_path)
        env = {
            "TAOS_TEST_SHOW_LINES": "dpms mode for screen eDP-1: off\ndpms mode for screen eDP-1: on\ndpms mode for screen eDP-1: on",
            "TAOS_TEST_SPECTACLE_EXIT": "3",
        }
        r = run_script(
            tmp_path,
            bindir,
            calls_dir,
            ["spectacle", "--background", "--nonotify", "--fullscreen"],
            env,
        )
        assert r.returncode == 3, r.stderr
        kd = calls(calls_dir, "kscreen-doctor")
        assert kd[-1] == "kscreen-doctor --dpms off", kd
        assert "kscreen-doctor --dpms on" in kd
        assert calls(calls_dir, "spectacle") == [
            "spectacle --background --nonotify --fullscreen"
        ]
        lg = calls(calls_dir, "logger")
        assert len(lg) == 1, lg

    def test_attached_no_kscreen_doctor_call_at_all(
        self, tmp_path: Path
    ) -> None:
        bindir, calls_dir = stub_bin(tmp_path)
        script_dir = tmp_path / "scriptdir"
        script_dir.mkdir()
        (script_dir / "taos-screenshot").write_bytes(SCRIPT.read_bytes())
        (script_dir / "taos-screenshot").chmod(0o755)
        (script_dir / "taos-display-attached").write_text("#!/bin/sh\nexit 0\n")
        (script_dir / "taos-display-attached").chmod(0o755)
        runtime = tmp_path / "run"
        runtime.mkdir()
        env = {
            "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""),
            "XDG_RUNTIME_DIR": str(runtime),
            "TAOS_TEST_CALLS_DIR": str(calls_dir),
            "TAOS_TEST_SHOW_LINES": "dpms mode for screen eDP-1: off",
        }
        r = subprocess.run(
            ["sh", str(script_dir / "taos-screenshot"), "spectacle", "--fullscreen"],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert r.returncode == 0, r.stderr
        assert calls(calls_dir, "kscreen-doctor") == [], "no kscreen-doctor while attached"
        assert calls(calls_dir, "spectacle") == ["spectacle --fullscreen"]

    def test_query_fails_spectacle_still_runs_no_on(
        self, tmp_path: Path
    ) -> None:
        bindir, calls_dir = stub_bin(tmp_path)
        env = {"TAOS_TEST_KSCREEN_EXIT": "1"}
        r = run_script(
            tmp_path,
            bindir,
            calls_dir,
            ["spectacle", "--background", "--nonotify", "--fullscreen"],
            env,
        )
        assert r.returncode == 0, r.stderr
        kd = calls(calls_dir, "kscreen-doctor")
        assert kd == ["kscreen-doctor --dpms show"], kd
        assert "kscreen-doctor --dpms on" not in kd
        assert "kscreen-doctor --dpms off" not in kd
        assert calls(calls_dir, "spectacle") == [
            "spectacle --background --nonotify --fullscreen"
        ]
        assert calls(calls_dir, "logger") == []

    def _capture(self, tmp_path: Path, answers: list[str], *args: str) -> list[str]:
        bindir, calls_dir = stub_bin(tmp_path)
        r = run_script(
            tmp_path,
            bindir,
            calls_dir,
            [*args, "spectacle", "--fullscreen"],
            {"TAOS_TEST_SHOW_LINES": "\n".join(answers)},
        )
        assert r.returncode == 0, r.stderr
        assert calls(calls_dir, "spectacle") == ["spectacle --fullscreen"]
        return [c.removeprefix("kscreen-doctor ") for c in calls(calls_dir, "kscreen-doctor")]

    def test_only_the_monitor_that_slept_goes_back_to_sleep(self, tmp_path: Path) -> None:
        one = "dpms mode for screen HDMI-A-1: off|dpms mode for screen DP-1: on|dpms mode for screen DP-2: on"
        on = one.replace("off", "on")
        assert self._capture(tmp_path, [one, on, on]) == [
            "--dpms show",
            "--dpms on",
            "--dpms show",
            "--dpms show",
            "--dpms off --dpms-excluded DP-1 --dpms-excluded DP-2",
        ]

    def test_all_monitors_slept_all_go_back_to_sleep(self, tmp_path: Path) -> None:
        off = "dpms mode for screen HDMI-A-1: off|dpms mode for screen DP-1: off"
        on = off.replace("off", "on")
        assert self._capture(tmp_path, [off, on, on])[-1] == "--dpms off"

    def test_a_sleeper_unplugged_meanwhile_leaves_the_others_on(self, tmp_path: Path) -> None:
        # kscreen-doctor with every monitor excluded switches ALL of them.
        one = "dpms mode for screen HDMI-A-1: off|dpms mode for screen DP-1: on"
        got = self._capture(tmp_path, [one, one.replace("off", "on"), "dpms mode for screen DP-1: on"])
        assert not [c for c in got if c.startswith("--dpms off")], got

    def test_no_answer_after_the_capture_switches_nothing_off(self, tmp_path: Path) -> None:
        one = "dpms mode for screen HDMI-A-1: off|dpms mode for screen DP-1: on"
        got = self._capture(tmp_path, [one, one.replace("off", "on")])
        assert not [c for c in got if c.startswith("--dpms off")], got

    def test_region_capture_leaves_the_monitors_on(self, tmp_path: Path) -> None:
        # Somebody has just drawn on that monitor.
        off = "dpms mode for screen DP-1: off"
        got = self._capture(tmp_path, [off, off.replace("off", "on")] * 2, "--no-limit")
        assert "--dpms on" in got and not [c for c in got if c.startswith("--dpms off")], got

    def test_display_never_comes_on_at_most_ten_further_queries_then_capture(
        self, tmp_path: Path
    ) -> None:
        bindir, calls_dir = stub_bin(tmp_path)
        env = {
            "TAOS_TEST_SHOW_LINES": "\n".join(
                ["dpms mode for screen eDP-1: off"] * 12
            )
        }
        r = run_script(
            tmp_path,
            bindir,
            calls_dir,
            ["spectacle", "--background", "--nonotify", "--fullscreen"],
            env,
        )
        assert r.returncode == 0, r.stderr
        kd = calls(calls_dir, "kscreen-doctor")
        assert kd.count("kscreen-doctor --dpms show") == 12, kd
        assert kd.count("kscreen-doctor --dpms on") == 1, kd
        assert kd.count("kscreen-doctor --dpms off") == 1, kd
        assert kd[-1] == "kscreen-doctor --dpms off", kd
        assert calls(calls_dir, "spectacle") == [
            "spectacle --background --nonotify --fullscreen"
        ]
        sleeps = calls(calls_dir, "sleep")
        assert len(sleeps) <= 10, sleeps


def load_bridge():
    """Import the bridge script (a stdlib-only standalone program) by path."""
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader(
        "taos_kwin_bridge_under_test", str(BRIDGE)
    )
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class TestBridgeScreenshotCommands:
    def test_screenshot_commands_start_with_taos_screenshot(
        self,
    ) -> None:
        mod = load_bridge()
        expected = os.path.join(mod.PREFIX, "bin/taos-screenshot")
        screenshot = mod.COMMANDS["screenshot"]
        region = mod.COMMANDS["screenshot-region"]
        assert screenshot[0] == expected, screenshot
        assert region[0] == expected, region
        assert screenshot[1:] == [
            "spectacle",
            "--background",
            "--nonotify",
            "--fullscreen",
        ]
        assert region[1:] == [
            "--no-limit",
            "spectacle",
            "--background",
            "--nonotify",
            "--region",
        ]
        assert "--no-limit" not in screenshot
        assert "--no-limit" in region
