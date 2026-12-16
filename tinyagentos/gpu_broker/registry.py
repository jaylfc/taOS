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

``worker`` names a registered cluster worker whose cards the engine runs on; the
broker then reads that worker's per-card heartbeat instead of this host's probe
(``card_source.py``). Absent = this controller. All engines must be on one host.

``config.server["gpu_image_engine"]`` names the engine image jobs run on
(default ``comfyui``). Nothing is hard-coded: a missing URL is a config error.
"""
from __future__ import annotations

from dataclasses import dataclass

KINDS = ("strata-ctl", "comfyui")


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


def parse_engine_specs(server_cfg: dict) -> list[EngineSpec]:
    specs: list[EngineSpec] = []
    for raw in (server_cfg or {}).get("gpu_engines") or []:
        name, kind, url = raw.get("name"), raw.get("kind"), raw.get("url")
        if not name or kind not in KINDS or not url:
            raise EngineConfigError(f"gpu_engines entry needs name, kind in {KINDS} and url: {raw!r}")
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
        ))
    return specs
