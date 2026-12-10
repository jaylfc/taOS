"""taos-display-attached / taos-display-wake: a remote attach holds the display.

While a remote attach (Pocket Commander, later taos-stream/taos-cast) holds a
KWin virtual output that replaces a physical output, the holder writes one
JSON object to $XDG_RUNTIME_DIR/taos/display-attached with the holder pid, the
virtual output name and the physical output it replaces, and removes the file
on exit. While that file is held by a live pid, taOS display sleep and wake
must leave the physical outputs alone, or they fight the attach.

These tests drive the real scripts with a private XDG_RUNTIME_DIR and a
private PATH whose kscreen-doctor / taos-kwin-display are stubs that record
what the wake script calls.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SESSION = REPO / "native" / "kwin" / "session"
ATTACHED = SESSION / "taos-display-attached"
WAKE = SESSION / "taos-display-wake"


def write_attached_file(runtime: Path, payload) -> None:
    (runtime / "taos").mkdir(parents=True, exist_ok=True)
    (runtime / "taos" / "display-attached").write_text(
        payload if isinstance(payload, str) else json.dumps(payload)
    )


def run_attached(runtime: Path, *args: str) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", ""), "XDG_RUNTIME_DIR": str(runtime)}
    return subprocess.run([str(ATTACHED), *args], env=env, capture_output=True, text=True)


@pytest.fixture
def child():
    proc = subprocess.Popen(["sleep", "300"])
    try:
        yield proc
    finally:
        proc.kill()
        proc.wait()


class TestTaosDisplayAttached:
    def test_no_file_is_not_attached(self, tmp_path: Path) -> None:
        (tmp_path / "run").mkdir()
        assert run_attached(tmp_path / "run").returncode == 1

    def test_live_pid_is_attached(self, tmp_path: Path, child: subprocess.Popen) -> None:
        write_attached_file(
            tmp_path / "run",
            {"pid": child.pid, "output": "taos-vout-1", "replaces": "HDMI-A-1"},
        )
        assert run_attached(tmp_path / "run").returncode == 0
        out = run_attached(tmp_path / "run", "-v")
        assert out.returncode == 0
        assert out.stdout == "HDMI-A-1\n"

    def test_dead_pid_is_not_attached(self, tmp_path: Path) -> None:
        proc = subprocess.Popen(["sleep", "300"])
        proc.kill()
        proc.wait()
        write_attached_file(
            tmp_path / "run",
            {"pid": proc.pid, "output": "taos-vout-1", "replaces": "HDMI-A-1"},
        )
        assert run_attached(tmp_path / "run").returncode == 1

    def test_garbage_json_is_not_attached(self, tmp_path: Path) -> None:
        write_attached_file(tmp_path / "run", "{not valid json")
        assert run_attached(tmp_path / "run").returncode == 1

    def test_string_pid_is_not_attached(self, tmp_path: Path) -> None:
        write_attached_file(
            tmp_path / "run", {"pid": "1234", "output": "taos-vout-1", "replaces": "HDMI-A-1"}
        )
        assert run_attached(tmp_path / "run").returncode == 1


class TestTaosDisplayWake:
    def _stub_bin(self, tmp_path: Path) -> tuple[Path, Path]:
        bindir = tmp_path / "bin"
        bindir.mkdir()
        logdir = tmp_path / "log"
        logdir.mkdir()
        (bindir / "kscreen-doctor").write_text(
            '#!/bin/sh\n'
            'printf "kscreen-doctor %s\\n" "$*" >> "${TAOS_TEST_CALLS_DIR}/kscreen-doctor"\n'
            "exit 0\n"
        )
        (bindir / "taos-kwin-display").write_text(
            '#!/bin/sh\n'
            'printf "taos-kwin-display %s\\n" "$*" >> "${TAOS_TEST_CALLS_DIR}/taos-kwin-display"\n'
            "exit 0\n"
        )
        for name in ("kscreen-doctor", "taos-kwin-display"):
            (bindir / name).chmod(0o755)
        return bindir, logdir

    def _run_wake(
        self, tmp_path: Path, bindir: Path, logdir: Path, runtime: Path
    ) -> subprocess.CompletedProcess:
        env = {
            "PATH": f"{bindir}:{os.environ.get('PATH', '')}",
            "XDG_RUNTIME_DIR": str(runtime),
            "TAOS_TEST_CALLS_DIR": str(logdir),
        }
        return subprocess.run(["sh", str(WAKE)], env=env, capture_output=True, text=True)

    def calls(self, logdir: Path, name: str) -> str:
        p = logdir / name
        return p.read_text() if p.exists() else ""

    def test_wake_skips_when_attached(self, tmp_path: Path, child: subprocess.Popen) -> None:
        runtime = tmp_path / "run"
        runtime.mkdir()
        write_attached_file(
            runtime,
            {"pid": child.pid, "output": "taos-vout-1", "replaces": "HDMI-A-1"},
        )
        bindir, logdir = self._stub_bin(tmp_path)
        r = self._run_wake(tmp_path, bindir, logdir, runtime)
        assert r.returncode == 0, r.stderr
        assert self.calls(logdir, "kscreen-doctor") == "", "kscreen-doctor must not run while attached"
        assert self.calls(logdir, "taos-kwin-display") == "", "taos-kwin-display must not run while attached"

    def test_wake_runs_normal_path_when_not_attached(self, tmp_path: Path) -> None:
        runtime = tmp_path / "run"
        runtime.mkdir()
        bindir, logdir = self._stub_bin(tmp_path)
        r = self._run_wake(tmp_path, bindir, logdir, runtime)
        assert r.returncode == 0, r.stderr
        kd = self.calls(logdir, "kscreen-doctor")
        assert "kscreen-doctor --dpms off" in kd and "kscreen-doctor --dpms on" in kd, kd
        assert "taos-kwin-display apply" in self.calls(logdir, "taos-kwin-display")
