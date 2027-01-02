"""Service configuration, from the environment.

Every setting is a TAOS_IMAGE_EDIT_* variable so the installer
(part 2 of #4491) and operators can tune the service without code
changes. The defaults are deliberately conservative for the small
CPU-only boxes this service targets.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path

_SERVICE_DIR = Path(__file__).resolve().parent.parent


def default_threads() -> int:
    """Half the logical CPUs, rounded down, with a minimum of one.

    On a one-CPU host the default is therefore that single CPU. This
    only caps the ONNX Runtime intra-op thread pool; it does not
    reserve CPU capacity for the controller or any other process.
    """
    return max(1, (os.cpu_count() or 2) // 2)


def _validate_host(host: str, *, allow_non_loopback: bool = False) -> None:
    """Refuse non-loopback bind addresses, unless explicitly allowed.

    The service has no login of its own, so it must not be reachable
    from the network. The one allowed exception is the service's own
    container (part 2 of #4491): inside it the service binds 0.0.0.0 so
    the published port can reach it, and the installer publishes that
    port on the host's loopback only — the network boundary is the
    host's loopback, and TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK is how the
    installer says this bind is that case, never a default.
    """
    candidate = host.strip()
    if candidate.lower() == "localhost":
        return
    try:
        address = ipaddress.ip_address(candidate.strip("[]"))
    except ValueError:
        raise ValueError(
            "TAOS_IMAGE_EDIT_HOST must be a loopback address (127.0.0.1, ::1 or localhost)"
        ) from None
    if not address.is_loopback and not allow_non_loopback:
        raise ValueError(
            "TAOS_IMAGE_EDIT_HOST must be a loopback address: "
            "the image-edit service has no login and refuses to bind "
            f"{host!r} (set TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK=1 only for "
            "the service's own container, whose port is published on the "
            "host's loopback)"
        )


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
    max_result_dimension: int = 8192
    max_upscale_tiles: int = 64
    host: str = "127.0.0.1"
    port: int = 30910
    max_waiting: int = 1
    allow_non_loopback: bool = False
    unload_after_seconds: int = 300

    def __post_init__(self) -> None:
        _validate_host(self.host, allow_non_loopback=self.allow_non_loopback)
        if not 30000 <= self.port <= 32767:
            raise ValueError("TAOS_IMAGE_EDIT_PORT must be in the taOS range 30000-32767")
        if self.max_waiting < 0:
            raise ValueError("TAOS_IMAGE_EDIT_MAX_WAITING must be >= 0")
        if self.threads < 1:
            # 0 does not mean "no threads" to ONNX Runtime: it means
            # every core, the opposite of what the operator asked for.
            raise ValueError("TAOS_IMAGE_EDIT_THREADS must be >= 1")
        if self.max_upload_bytes < 1:
            raise ValueError("TAOS_IMAGE_EDIT_MAX_UPLOAD_MB must be >= 1")
        if self.max_dimension < 1:
            raise ValueError("TAOS_IMAGE_EDIT_MAX_DIMENSION must be >= 1")
        if self.max_result_dimension < 1:
            raise ValueError("TAOS_IMAGE_EDIT_MAX_RESULT_DIMENSION must be >= 1")
        if self.max_upscale_tiles < 1:
            raise ValueError("TAOS_IMAGE_EDIT_MAX_UPSCALE_TILES must be >= 1")
        if self.unload_after_seconds < 0:
            raise ValueError("TAOS_IMAGE_EDIT_UNLOAD_AFTER_SECONDS must be >= 0")

    @property
    def request_body_limit(self) -> int:
        """Byte ceiling for the whole JSON request body.

        Sized from the per-payload decoded limit: two base64 payloads
        (4 encoded bytes per 3 decoded bytes) plus room for the JSON
        envelope and small extra fields.
        """
        encoded_payload = ((self.max_upload_bytes + 2) // 3) * 4
        return 2 * encoded_payload + 8192

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Settings":
        env = dict(os.environ) if env is None else env
        values: dict = {}
        if env.get("TAOS_IMAGE_EDIT_MODEL_DIR"):
            values["model_dir"] = Path(env["TAOS_IMAGE_EDIT_MODEL_DIR"])
        values["threads"] = _env_int(env, "TAOS_IMAGE_EDIT_THREADS", default_threads())
        values["max_upload_bytes"] = _env_int(env, "TAOS_IMAGE_EDIT_MAX_UPLOAD_MB", 20) * 1024 * 1024
        values["max_dimension"] = _env_int(env, "TAOS_IMAGE_EDIT_MAX_DIMENSION", 8192)
        values["max_result_dimension"] = _env_int(
            env, "TAOS_IMAGE_EDIT_MAX_RESULT_DIMENSION", 8192
        )
        values["max_upscale_tiles"] = _env_int(env, "TAOS_IMAGE_EDIT_MAX_UPSCALE_TILES", 64)
        if env.get("TAOS_IMAGE_EDIT_HOST"):
            values["host"] = env["TAOS_IMAGE_EDIT_HOST"]
        values["allow_non_loopback"] = (
            env.get("TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK", "").strip().lower()
            in ("1", "true", "yes")
        )
        values["port"] = _env_int(env, "TAOS_IMAGE_EDIT_PORT", 30910)
        values["max_waiting"] = _env_int(env, "TAOS_IMAGE_EDIT_MAX_WAITING", 1)
        values["unload_after_seconds"] = _env_int(
            env, "TAOS_IMAGE_EDIT_UNLOAD_AFTER_SECONDS", 300
        )
        return cls(**values)
