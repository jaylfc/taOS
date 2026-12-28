"""The installer's question goes only to the server with the pinned certificate."""
from __future__ import annotations

import os
import subprocess
import sys

from tinyagentos.device_tls import load_or_create_device_tls_cert

from .test_pinned import _ROOT, world  # noqa: F401  (fixture)


def test_another_certificate_gets_no_request_at_all(world, tmp_path):  # noqa: F811
    server = world.server()
    (tmp_path / "other").mkdir()
    other = load_or_create_device_tls_cert(tmp_path / "other")[2]
    done = subprocess.run(
        [sys.executable, "-m", "tinyagentos.session_collector.ask", "--controller", server.url,
         "--fingerprint", other, "--machine", "workbench",
         "--credential-file", str(tmp_path / "credential")],
        capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONPATH": str(_ROOT)})
    assert done.returncode == 1 and server.got == []
    assert "Traceback" not in done.stderr, done.stderr
    assert "cannot reach the controller" in done.stdout
    assert not (tmp_path / "credential").exists()
