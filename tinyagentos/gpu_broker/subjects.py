"""Everything the graphics settings can place: engines, apps that use a card, known models.

Each subject carries its placement (``gpus: "any"`` and no limits when none is
stored), whether a row is stored, the device that hosts it and which limits
admission enforces for its kind (``placement_resolve.ENFORCED``), so a face never
offers a limit that does nothing; an engine that never runs queue jobs (not an image kind)
has none applied. ``host`` has the shape of the engines-on-workers
design, ``{kind: controller|worker, name, host_id}``; it is ``None`` when taOS
cannot tell where the subject lives (never guessed as this controller).

Pure: the route gathers the sources and hands them here.
"""
from __future__ import annotations

from tinyagentos.gpu_broker.engine_kinds import runs_images
from tinyagentos.gpu_broker.placement_resolve import ENFORCED, NOT_APPLIED
from tinyagentos.gpu_broker.registry import restart_support
from tinyagentos.gpu_placement import GpuPlacement, default_placement

KIND_ORDER = ("engine", "app", "model")
NPU_FORMATS = ("rkllm", "hef")  # files for a neural accelerator, not for a graphics card
NO_RESTART = "only engines restart from here, through their engine-ctl"
_LOCAL_HOSTS = ("", "127.0.0.1", "localhost", "::1")


def controller_host() -> dict:
    return {"kind": "controller", "name": None, "host_id": None}


def worker_host(name: str) -> dict:
    # workers are keyed by name today; host_id stays null until the cluster has an immutable node id
    return {"kind": "worker", "name": name, "host_id": None}


def engine_host(spec) -> dict:
    return worker_host(spec.worker) if spec.worker else controller_host()


def app_host(location: dict | None) -> dict | None:
    """This controller only for a recorded local runtime; unknown for an unrecorded one (no app_runtime
    row: never guessed as this controller) and for a remote one (its address is no name)."""
    if location is not None and (location.get("runtime_host") or "") in _LOCAL_HOSTS:
        return controller_host()
    return None


def uses_gpu(manifest) -> bool:
    """Does the app's manifest ask for a graphics card (a docker gpu block, a container gpu, a gpu requirement)?"""
    install = manifest.install if isinstance(manifest.install, dict) else {}
    if _asks(install.get("gpu")):
        return True
    try:
        container = manifest.container_spec()
    except ValueError:  # a malformed container block: the store refuses it at install, so no card either
        container = None
    if container is not None and container.gpu != "none":
        return True
    requires = manifest.requires if isinstance(manifest.requires, dict) else {}
    return bool(requires.get("gpu") or requires.get("gpu_recommended"))


def _asks(block) -> bool:
    """A docker ``gpu`` block asks for a card unless it is empty or says none."""
    if isinstance(block, dict):
        return bool(block) and str(block.get("device", "any")).lower() != "none"
    if isinstance(block, str):
        return block.strip().lower() not in ("", "none", "false", "no")
    return bool(block)


def _placement_view(p: GpuPlacement) -> dict:
    d = p.to_dict()
    return {"gpus": d["gpus"], "ram_limit_mib": d["ram_limit_mib"], "vram_budget_mib": d["vram_budget_mib"]}


class SubjectList:
    """Subjects merged from every source, keyed by (kind, id); stored placements fill in the rest."""

    def __init__(self, stored: list[GpuPlacement]):
        self._stored = {(p.kind, p.subject_id): p for p in stored}
        self._rows: dict[tuple[str, str], dict] = {}

    def add(self, kind: str, sid: str, *, source: str, name: str | None = None, host: dict | None = None,
            **extra) -> None:
        row = self._rows.get((kind, sid))
        if row is None:
            placement = self._stored.get((kind, sid)) or default_placement(kind, sid)
            row = {"kind": kind, "id": sid, "name": name or sid, "placement": _placement_view(placement),
                   "stored": (kind, sid) in self._stored, "host": host, "enforced": dict(ENFORCED[kind]),
                   "sources": []}
            self._rows[(kind, sid)] = row
        if row["host"] is None and host is not None:
            row["host"] = host
        if name and row["name"] == sid:
            row["name"] = name
        if source not in row["sources"]:
            row["sources"].append(source)
        row.update(extra)

    def add_engine(self, spec) -> None:
        supported, why = restart_support(spec)
        # admission looks up the placement of the engine a job runs on, which is always an image kind
        enforced = dict(ENFORCED["engine"] if runs_images(spec.kind) else NOT_APPLIED)
        self.add("engine", spec.name, source="config", name=spec.display_label, host=engine_host(spec),
                 engine_kind=spec.kind, restart={"supported": supported, "reason": why}, enforced=enforced)

    def view(self, unknown: dict[str, str], kind: str | None = None) -> dict:
        for (k, sid) in self._stored:  # a stored row whose subject no source lists still shows
            if (k, sid) not in self._rows:
                self.add(k, sid, source="placement")
        for row in self._rows.values():
            row.setdefault("restart", {"supported": False, "reason": NO_RESTART})
        rows = sorted(self._rows.values(), key=lambda r: (KIND_ORDER.index(r["kind"]), r["name"].casefold(), r["id"]))
        if kind:
            rows = [r for r in rows if r["kind"] == kind]
        return {"subjects": rows, "enforcement": {k: dict(v) for k, v in ENFORCED.items()}, "unknown": unknown}
