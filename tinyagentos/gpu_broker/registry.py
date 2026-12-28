"""Engine registration by config.

``config.server["gpu_engines"]`` is a list of mappings::

    - name: strata
      kind: strata-ctl          # or comfyui; the table is engine_kinds.py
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
      memory_mib: 6144          # optional: graphics memory one job needs
      load_s: 10                # optional: seconds to load the model
      run_s: 30                 # optional: seconds one job runs

``worker`` names a registered cluster worker whose cards the engine runs on; the
broker then reads that worker's per-card heartbeat instead of this host's probe
(``card_source.py``). Absent = this controller. All engines must be on one host.

Each entry may carry ``label``, the name people see for the engine in events,
reasons and the taOStask app (defaults to ``name``).

``memory_mib``, ``load_s`` and ``run_s`` replace the adapter's own guess, each on
its own. A card smaller than ``memory_mib`` gets no job; the seconds set how long
other engines are asked to stay unloaded. A wrong value is a config error, never
the default in silence.

``config.server["gpu_image_engine"]`` names the engine image jobs run on
(default: the first engine of an image kind). Nothing is hard-coded: a missing
URL is a config error.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

from tinyagentos.gpu_broker.engine_kinds import ENGINE_KINDS, runs_images, url_is_ctl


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
    memory_mib: int | None = None        # what one job needs; None = the adapter's default
    load_s: float | None = None          # 0 is a figure, so test these with ``is not None``
    run_s: float | None = None

    @property
    def display_label(self) -> str:
        return self.label or self.name


def _memory_figure(name: str, raw: dict) -> int | None:
    value = raw.get("memory_mib")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise EngineConfigError(f"gpu_engines entry {name!r}: memory_mib must be a whole number above 0")
    return value


def _seconds_figure(name: str, raw: dict, key: str) -> float | None:
    value = raw.get(key)
    if value is None:
        return None
    # the upper bound also refuses infinity and a whole number no float can hold; nan fails every comparison
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= sys.float_info.max:
        raise EngineConfigError(f"gpu_engines entry {name!r}: {key} must be a number of seconds, 0 or more")
    return value


def parse_engine_specs(server_cfg: dict) -> list[EngineSpec]:
    specs: list[EngineSpec] = []
    kinds = tuple(ENGINE_KINDS)  # a tuple: a list as kind is then refused below, not a TypeError
    for raw in (server_cfg or {}).get("gpu_engines") or []:
        name, kind, url = raw.get("name"), raw.get("kind"), raw.get("url")
        if not name or kind not in kinds or not url:
            raise EngineConfigError(f"gpu_engines entry needs name, kind in {kinds} and url: {raw!r}")
        worker = raw.get("worker")
        if worker is not None and (not isinstance(worker, str) or not worker.strip()):
            raise EngineConfigError(f"gpu_engines entry {name!r}: worker must be a non-empty worker name")
        specs.append(EngineSpec(
            name=str(name), kind=kind, url=str(url).rstrip("/"),
            token_secret=raw.get("token_secret"), gpu=str(raw.get("gpu", "0")),
            exclusive=bool(raw.get("exclusive", False)), default=bool(raw.get("default", False)),
            ctl_url=str(raw["ctl_url"]).rstrip("/") if raw.get("ctl_url") else None,
            ctl_token_secret=raw.get("ctl_token_secret"),
            worker=worker.strip() if worker else None,
            label=str(raw["label"]) if raw.get("label") else None,
            memory_mib=_memory_figure(name, raw),
            load_s=_seconds_figure(name, raw, "load_s"), run_s=_seconds_figure(name, raw, "run_s"),
        ))
    return specs


def lifecycle_ctl(spec: EngineSpec) -> str | None:
    """Which engine-ctl can unload and load this engine: "self" (its url is the ctl),
    "ctl_url" (a separate sidecar starts and stops its server) or None (nothing can)."""
    if url_is_ctl(spec.kind):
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
    return [s.name for s in specs if runs_images(s.kind)]
