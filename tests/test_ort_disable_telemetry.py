"""tsk-duiuws: onnxruntime must not phone home when taOS starts it.

Recent onnxruntime releases (seen with 1.32.0 on Linux, the version taOS pins
in services/image-edit/requirements.txt) open an HTTPS connection to their maker
as soon as a model is loaded, unless ORT_DISABLE_TELEMETRY=1 is set before the
library starts. taOS starts onnxruntime in the image-edit service; the variable
is set there before the lazy import, and a value the user set stays.

The card's test: a child process sees 1 without a setting and 0 when the user
set 0. These tests drive the real image-edit entry point's environment setup in
a subprocess, so they are red before the fix (the variable is not set) and green
after.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[1] / "services" / "image-edit"

# A tiny program that imports the image-edit engine module the way the service
# does, then reports ORT_DISABLE_TELEMETRY. Importing the engine module must set
# the variable before onnxruntime could load (the lazy import is inside the
# session class, but the module-level setup runs on import).
_CHILD = (
    "import os, sys\n"
    "sys.path.insert(0, {service!r})\n"
    "import image_edit.engine  # noqa: F401  (module import sets the env)\n"
    "print(os.environ.get('ORT_DISABLE_TELEMETRY', '<unset>'))\n"
)


def _run_child(env_overrides: dict[str, str] | None) -> str:
    env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"}
    if env_overrides:
        env.update(env_overrides)
    proc = subprocess.run(
        [sys.executable, "-c", _CHILD.format(service=str(SERVICE_DIR))],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def test_child_sees_telemetry_disabled_without_a_setting():
    """No ORT_DISABLE_TELEMETRY in the environment: the service turns it on."""
    assert _run_child(None) == "1"


def test_child_keeps_a_user_set_zero():
    """The user set it to 0 (telemetry on): that value stays, not overwritten."""
    assert _run_child({"ORT_DISABLE_TELEMETRY": "0"}) == "0"


def test_child_keeps_a_user_set_one():
    """The user set it to 1: stays 1."""
    assert _run_child({"ORT_DISABLE_TELEMETRY": "1"}) == "1"