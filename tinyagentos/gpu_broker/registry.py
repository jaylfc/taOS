"""Engine registration by config.

``config.server["gpu_engines"]`` is a list of mappings::

    - name: strata
      kind: strata-ctl          # or comfyui
      url: <strata-ctl base URL>
      token_secret: <name of the secret holding the Bearer token>
      gpu: "0"                  # GPU index or UUID the engine lives on
      exclusive: true           # needs the card to itself
      default: true             # reloaded after a job
    - name: comfyui
      kind: comfyui
      url: <ComfyUI server URL>
      gpu: "0"
      ctl_url: <comfy-ctl base URL>          # optional: the broker starts the server for the job
      ctl_token_secret: <secret holding comfy-ctl's Bearer token>
      worker: <cluster worker name>          # optional: the engine runs on that worker
      label: <display name shown to people>   # optional, defaults to the name

``worker`` names a registered cluster worker whose cards the engine runs on; the
broker then reads that worker's per-card heartbeat instead of this host's probe
(``card_source.py``). Absent = this controller. All engines must be on one host.

Each entry may carry ``label``, the name people see for the engine in events,
reasons and the taOStask app (defaults to ``name``).

``config.server["gpu_image_engine"]`` names the engine image jobs run on
(default: the first engine of an image kind). Nothing is hard-coded: a missing
URL is a config error.
"""
from __future__ import annotations

from dataclasses import dataclass

KINDS = ("strata-ctl", "comfyui")
IMAGE_KINDS = ("comfyui",)  # kinds that can run an image job
CTL_KINDS = ("strata-ctl",)  # kinds whose url IS an engine-ctl sidecar (unload, load, status)


class EngineConfigError(ValueError):
    pass


@dataclass(frozen=True)
class EngineSpec:
    name: str
    kind: str
    url: str
    token_secret: str | None = None
    gpu: str = "0"
    exclusive: bool = False
    default: bool = False
    ctl_url: str | None = None          # comfy-ctl: starts and stops the engine's server
    ctl_token_secret: str | None = None
    worker: str | None = None           # cluster worker hosting the engine; None = this controller
    label: str | None = None             # display name; ``display_label`` falls back to the name
    memory_mib: int | None = None        # VRAM in MiB; None means use default (8192)

    @property
    def display_label(self) -> str:
        return self.label or self.name


def parse_engine_specs(server_cfg: dict) -> list[EngineSpec]:
    specs: list[EngineSpec] = []
    for raw in (server_cfg or {}).get("gpu_engines") or []:
        name, kind, url = raw.get("name"), raw.get("kind"), raw.get("url")
        if not name or kind not in KINDS or not url:
            raise EngineConfigError(f"gpu_engines entry needs name, kind in {KINDS} and url: {raw!r}")
        gpu = raw.get("gpu", "0")
        exclusive = bool(raw.get("exclusive", False))
        default = bool(raw.get("default", False))
        ctl_url = raw.get("ctl_url")
        ctl_token_secret = raw.get("ctl_token_secret")
        worker = raw.get("worker")
        if worker is not None and (not isinstance(worker, str) or not worker.strip()):
            raise EngineConfigError(f"gpu_engines entry {name!r}: worker must be a non-empty worker name")
        label = raw.get("label")
        memory_mib_raw = raw.get("memory_mib")
        if memory_mib_raw is not None:
            try:
                memory_mib = int(memory_mib_raw)
            except (ValueError, TypeError):
                raise EngineConfigError(f"gpu_engines entry {name!r}: memory_mib must be a positive integer, got {memory_mib_raw!r}")
            if memory_mib <= 0:
                raise EngineConfigError(f"gpu_engines entry {name!r}: memory_mib must be a positive integer, got {memory_mib}")
        else:
            memory_mib = None
        specs.append(EngineSpec(
            name=str(name), kind=kind, url=str(url).rstrip("/"),
            token_secret=raw.get("token_secret"), gpu=str(gpu),
            exclusive=exclusive, default=default,
            ctl_url=str(ctl_url).rstrip("/") if ctl_url else None,
            ctl_token_secret=ctl_token_secret,
            worker=worker.strip() if worker else None,
            label=str(raw["label"]) if raw.get("label") else None,
            memory_mib=memory_mib,
        ))
    return specs


def lifecycle_ctl(spec: EngineSpec) -> str | None:
    """Which engine-ctl can unload and load this engine: "self" (its url is the ctl),
    "ctl_url" (a separate sidecar starts and stops its server) or None (nothing can)."""
    if spec.kind in CTL_KINDS:
        return "self"
    return "ctl_url" if spec.ctl_url else None


def restart_support(spec: EngineSpec) -> tuple[bool, str | None]:
    """(can taOS restart it, the plain reason when it cannot)."""
    if lifecycle_ctl(spec) is not None:
        return True, None
    return False, (f"{spec.display_label} has no engine-ctl that can unload and load it, so taOS cannot "
                   "restart it; restart it where it runs")


def image_engine_names(specs) -> list[str]:
    """Engines that can run an image job, in registry order."""
    return [s.name for s in specs if s.kind in IMAGE_KINDS]
