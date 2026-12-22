"""Queue settings people can change (taOStask Settings, ``taosctl gpu config``, the API).

Stored in the queue database so they survive a restart; a missing key reads as
its default. ``gpu_image_engine`` must name an image engine in the registry and
``baseline_margin_mb`` / ``gpu_image_engine`` are applied to the running broker
at once. Bundle caps are stored and served; the broker does not bundle jobs yet.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields

from tinyagentos.gpu_broker.registry import IMAGE_KINDS

INT_KEYS = ("aging_after_s", "aging_after_maintenance_s", "max_wait_s", "bundle_max_jobs", "bundle_max_s",
            "baseline_margin_mb")
_HHMM_KEYS = ("night_window_start", "night_window_end")


class ConfigRejected(ValueError):
    """A setting that cannot be stored; the message says why."""


@dataclass
class QueueConfig:
    aging_after_s: int = 120
    aging_after_maintenance_s: int = 600
    max_wait_s: int = 900
    bundle_max_jobs: int = 5
    bundle_max_s: int = 60
    baseline_margin_mb: int = 256
    gpu_image_engine: str = ""


def image_engines(broker) -> list[str]:
    return [name for name, a in broker.adapters.items() if a.spec.kind in IMAGE_KINDS]


def validate(broker, changes: dict) -> dict:
    """The accepted subset of *changes*, or ConfigRejected naming the bad key."""
    known = {f.name for f in fields(QueueConfig)}
    out = {}
    for key, value in changes.items():
        if value is None:
            continue
        if key not in known:
            raise ConfigRejected(f"unknown setting {key!r}")
        if key in INT_KEYS:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ConfigRejected(f"{key} must be a whole number, 0 or more")
            if key in ("aging_after_s", "aging_after_maintenance_s", "bundle_max_jobs") and value < 1:
                raise ConfigRejected(f"{key} must be at least 1")
        elif key == "gpu_image_engine" and value not in image_engines(broker):
            raise ConfigRejected(f"{value!r} is not an image engine here; choose one of {image_engines(broker)}")
        out[key] = value
    return out


async def load(broker) -> QueueConfig:
    """Defaults from the running broker, overlaid with what was stored."""
    cfg = QueueConfig(baseline_margin_mb=broker.t.baseline_margin_mb, gpu_image_engine=broker.image_engine)
    stored = await broker.store.get_config()
    for key, value in stored.items():
        if hasattr(cfg, key):
            setattr(cfg, key, value)
    if cfg.gpu_image_engine not in image_engines(broker):
        cfg.gpu_image_engine = broker.image_engine
    apply(broker, cfg)
    return cfg


def apply(broker, cfg: QueueConfig) -> None:
    broker.t.baseline_margin_mb = cfg.baseline_margin_mb
    broker.image_engine = cfg.gpu_image_engine
    broker.qcfg = cfg


def view(broker, cfg: QueueConfig) -> dict:
    return {**asdict(cfg), "image_engines": image_engines(broker)}
