"""Start-first controller handover: an update must not cause agent-visible errors.

The new controller comes up healthy on the same port before the old one stops,
and clients never get a refused connection. Runs the real controller
(``python -m tinyagentos``) as a subprocess.

The handover is triggered with ``POST /api/system/handover`` (loopback-only,
like the systemd stop hook's ``prepare-shutdown``).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import pytest
import yaml


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _write_config(data_dir: Path, port: int) -> Path:
    config = {
        "server": {"host": "127.0.0.1", "port": port},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    config_path = data_dir / "config.yaml"
    config_path.write_text(yaml.dump(config))
    (data_dir / ".setup_complete").touch()
    return config_path


class TestControllerHandover:
    @pytest.mark.timeout(90)
    def test_start_first_handover_no_refused_connection(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        port = _free_port()
        _write_config(data_dir, port)

        env = dict(os.environ)
        env["TAOS_DATA_DIR"] = str(data_dir)
        env["TAOS_PORT"] = str(port)
        env["TAOS_MDNS"] = "0"

        proc = subprocess.Popen(
            [sys.executable, "-m", "tinyagentos"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        healthy = False
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError(
                    f"controller exited early with code {proc.returncode} "
                    f"before health check"
                )
            try:
                resp = httpx.get(f"{base}/api/health", timeout=1.0)
                if resp.status_code == 200:
                    healthy = True
                    break
            except (httpx.ConnectError, httpx.TimeoutException):
                pass
            time.sleep(0.25)
        assert healthy, "controller did not become healthy within 30s"

        # Client loop: a request every 50 ms, recording connection errors and
        # statuses. 503s are drain responses and must be retried successfully.
        errors: list[str] = []
        statuses: list[int] = []
        stop = threading.Event()

        def loop() -> None:
            while not stop.is_set():
                try:
                    with httpx.Client(timeout=2.0) as client:
                        resp = client.get(f"{base}/api/health")
                    statuses.append(resp.status_code)
                except httpx.ConnectError as exc:  # no refused connection allowed
                    errors.append(f"connect:{exc!r}")
                except httpx.HTTPError as exc:
                    errors.append(f"http:{exc!r}")
                stop.wait(0.05)

        loop_thread = threading.Thread(target=loop, daemon=True)
        loop_thread.start()

        # One "long" request: read /api/health then hold the connection open
        # for a couple of seconds so it is in flight across the handover and
        # must complete before the old controller exits.
        long_ok = False
        long_error: str | None = None

        def long_request() -> None:
            nonlocal long_ok, long_error
            try:
                with httpx.stream("GET", f"{base}/api/health", timeout=10.0) as resp:
                    if resp.status_code != 200:
                        long_error = f"status {resp.status_code}"
                        return
                    for _ in resp.iter_bytes():
                        pass
                    # Hold the connection open (in flight) across the handover.
                    time.sleep(2.0)
                long_ok = True
            except Exception as exc:  # noqa: BLE001 - capture for the assertion
                long_error = f"{type(exc).__name__}: {exc}"

        long_thread = threading.Thread(target=long_request, daemon=True)
        long_thread.start()

        # Let the long request get in flight, then trigger the handover.
        time.sleep(0.5)
        try:
            resp = httpx.post(f"{base}/api/system/handover", timeout=5.0)
        except httpx.HTTPError as exc:
            errors.append(f"handover:{exc!r}")
            resp = None

        # The old controller must exit cleanly once the successor owns the port.
        try:
            rc = proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise AssertionError("old controller did not exit after handover")
        stop.set()
        loop_thread.join(timeout=5)
        long_thread.join(timeout=10)

        assert rc == 0, f"old controller exited with code {rc}, expected 0"
        assert not errors, f"connection or HTTP errors during handover: {errors}"
        assert all(s in (200, 503) for s in statuses), (
            f"unexpected statuses during handover: {sorted(set(statuses))[:10]}"
        )
        # Every drain 503 must have been retried successfully (a 200 appears
        # after it), and the long in-flight request must complete.
        if 503 in statuses:
            first_503 = statuses.index(503)
            assert 200 in statuses[first_503:], (
                "drain 503 was never retried successfully"
            )
        assert long_ok, f"long request did not complete: {long_error}"

        # The successor must still be serving the port after the old process
        # exited (no refused connection).
        deadline = time.time() + 15
        successor_ok = False
        while time.time() < deadline:
            try:
                resp = httpx.get(f"{base}/api/health", timeout=1.0)
                if resp.status_code == 200:
                    successor_ok = True
                    break
            except (httpx.ConnectError, httpx.TimeoutException):
                pass
            time.sleep(0.25)
        assert successor_ok, "successor controller is not serving the port"

        # Stop any successor processes this test spawned (a unique pid file is
        # written per handover so earlier successors are never clobbered).
        for pid_file in Path(tempfile.gettempdir()).glob(f"taos-handover-successor-{port}-*.pid"):
            try:
                os.kill(int(pid_file.read_text().strip()), 15)
            except OSError:
                pass
