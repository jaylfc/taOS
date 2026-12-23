"""Service configuration, from the environment.

Every setting is a TAOS_IMAGE_EDIT_* variable so the installer
(part 2 of #4491) and operators can tune the service without code
changes. The defaults are deliberately conservative for the small
CPU-only boxes this service targets.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

_SERVICE_DIR = Path(__file__).resolve().parent.parent


def default_threads() -> int:
    """Half the logical CPUs, at least one.

    The engine decision for #4491: the inference thread count must be
    settable and must not default to all cores, so the service cannot
    starve the box it shares with the controller.
    """
    return max(1, (os.cpu_count() or 2) // 2)


def _env_int(env: dict, name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from None


@dataclass(frozen=True)
class Settings:
    model_dir: Path = field(default_factory=lambda: _SERVICE_DIR / "models")
    threads: int = field(default_factory=default_threads)
    max_upload_bytes: int = 20 * 1024 * 1024
    max_dimension: int = 8192
    host: str = "127.0.0.1"
    port: int = 8091

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Settings":
        env = dict(os.environ) if env is None else env
        values: dict = {}
        if env.get("TAOS_IMAGE_EDIT_MODEL_DIR"):
            values["model_dir"] = Path(env["TAOS_IMAGE_EDIT_MODEL_DIR"])
        values["threads"] = _env_int(env, "TAOS_IMAGE_EDIT_THREADS", default_threads())
        values["max_upload_bytes"] = _env_int(env, "TAOS_IMAGE_EDIT_MAX_UPLOAD_MB", 20) * 1024 * 1024
        values["max_dimension"] = _env_int(env, "TAOS_IMAGE_EDIT_MAX_DIMENSION", 8192)
        if env.get("TAOS_IMAGE_EDIT_HOST"):
            values["host"] = env["TAOS_IMAGE_EDIT_HOST"]
        values["port"] = _env_int(env, "TAOS_IMAGE_EDIT_PORT", 8091)
        return cls(**values)
