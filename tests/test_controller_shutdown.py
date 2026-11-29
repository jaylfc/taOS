"""Controller shutdown: SIGTERM must exit the process within 5s with code 0,
and no non-daemon thread may outlive the app lifespan.

The restart path (taOS updates) restarts the controller; agents must never see
an error during an update. A plain `systemctl stop` reproduces the hang: idle
aiosqlite worker threads keep the process alive until systemd's
TimeoutStopSec (45s) and then SIGKILL.

The lifespan shutdown half (tinyagentos/app.py) must close every store's
aiosqlite connection so the worker threads exit, and no non-daemon thread
may outlive the app.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import yaml

from tinyagentos.app import create_app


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


class TestControllerShutdown:
    """End-to-end: real controller subprocess started with `python -m
    tinyagentos`, health-checked, then SIGTERM'd. Must exit <=5s with code 0."""

    @pytest.mark.timeout(60)
    def test_controller_exits_on_sigterm(self, tmp_path):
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

        proc.send_signal(signal.SIGTERM)
        try:
            rc = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise AssertionError(
                "controller did not exit within 5s after SIGTERM"
            )

        assert rc == 0, f"controller exited with code {rc}, expected 0"

    def test_no_non_daemon_threads_after_lifespan(self, tmp_path):
        """Unit test: after the lifespan context manager exits,
        threading.enumerate() must have no non-daemon thread besides main."""
        data_dir = tmp_path / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        port = _free_port()
        _write_config(data_dir, port)

        app = create_app(data_dir=data_dir)

        import anyio

        anyio.run(_run_lifespan, app)

        non_daemon = [
            t
            for t in threading.enumerate()
            if t is not threading.current_thread()
            and not t.daemon
            and not t.name.startswith("pytest_timeout")
        ]
        assert not non_daemon, (
            "non-daemon threads still alive after lifespan exit: "
            f"{[(t.name, t.ident) for t in non_daemon]}"
        )


async def _run_lifespan(app):
    async with app.router.lifespan_context(app):
        pass
