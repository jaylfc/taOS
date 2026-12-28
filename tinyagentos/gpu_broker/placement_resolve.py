"""Which cards may a job use? Placement resolved model -> engine -> app and intersected.

Every layer that is pinned narrows the set of cards; a job may only use a card
every layer allows. The engine's own card (``fixed_card``) is a layer too when
the engine cannot move. An empty result carries a plain reason naming the two
layers that disagree, so a blocked job can tell the person why.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from tinyagentos.gpu_probe import GpuDevice

# Which stored settings admission applies, per subject kind. GET /api/gpu/subjects reports
# this table so a face never offers a limit that does nothing; tests hold resolve() to it.
# A RAM cap is now enforced for apps and engines too, the same way it is for a model: the
# tightest cap among the layers a job passes through is what the job runs under. Only the
# engine a job runs on (an image kind) is looked up, so an engine of another kind has none
# of these applied (NOT_APPLIED).
ENFORCED = {
    "app": {"gpus": True, "ram_limit": True, "vram_budget": True},
    "engine": {"gpus": True, "ram_limit": True, "vram_budget": True},
    "model": {"gpus": True, "ram_limit": True, "vram_budget": True},
}
NOT_APPLIED = {"gpus": False, "ram_limit": False, "vram_budget": False}


class PlacementRefused(RuntimeError):
    """The job can never run under the current placement; the message is the reason."""


@dataclass
class Resolution:
    devices: list[GpuDevice] = field(default_factory=list)
    reason: str | None = None
    ram_limit_mib: int | None = None  # the tightest cap a job runs under, if it has one


def engine_label(engine: str, label: str | None = None) -> str:
    """The name people see: the registry label when there is one, else the engine name."""
    return label or engine


def _names(devs: list[GpuDevice]) -> str:
    return ", ".join(d.name for d in devs)


async def resolve(store, devices: list[GpuDevice], *, engine: str, model: str | None = None,
                  app: str | None = None, fixed_card: str | None = None,
                  need_mb: int | None = None, label: str | None = None) -> Resolution:
    """Cards allowed for (model, engine, app), with a reason when none is.

    ``fixed_card`` is the card an engine that cannot move runs on. ``need_mb``
    rules out cards too small to ever hold the job. ``label`` is the engine's
    display name from the registry, used in reasons.
    """
    label = engine_label(engine, label)
    engine_pl = await store.get("engine", engine)
    model_pl = await store.get("model", model) if model else None
    app_pl = await store.get("app", app) if app else None
    # (subject, allowed cards, the placement it came from or None for the engine's own card)
    layers = [(label, engine_pl.allowed_devices(devices), engine_pl, "engine")]
    if model_pl:
        layers.append((f"model {model}", model_pl.allowed_devices(devices), model_pl, "model"))
    if app_pl:
        layers.append((f"app {app}", app_pl.allowed_devices(devices), app_pl, "app"))
    if fixed_card is not None:
        host = [d for d in devices if d.uuid == fixed_card or str(d.index) == fixed_card]
        layers.append((label, host, None, None))
    # The RAM cap a job runs under: the tightest cap among the layers that enforce one.
    ram = min((pl.ram_limit_mib for _, _, pl, kind in layers
               if pl is not None and ENFORCED[kind]["ram_limit"] and pl.ram_limit_mib is not None),
              default=None)
    for subject, allowed, pl, _kind in layers:
        if not allowed:
            where = f"is limited to GPU {', '.join(pl.gpus)}" if pl else f"runs on GPU {fixed_card}"
            return Resolution([], f"{subject} {where}, which is not present", ram)
    current, pinned = list(devices), None  # pinned: the latest layer that narrowed the set
    for subject, allowed, pl, _kind in layers:
        keep = {d.uuid for d in allowed}
        if not any(d.uuid in keep for d in current):
            return Resolution([], _conflict(pinned, subject, allowed, pl is None, label), ram)
        current = [d for d in current if d.uuid in keep]
        if len(allowed) < len(devices):
            pinned = (subject, allowed)
    over = _over_budget([(label, "engine", engine_pl), (f"model {model}", "model", model_pl),
                         (f"app {app}", "app", app_pl)], need_mb)
    if over:
        return Resolution([], over, ram)
    if need_mb and ram and need_mb > ram:
        if model_pl and model_pl.ram_limit_mib == ram:
            return Resolution([], f"model {model} needs {need_mb} MiB but is limited to {ram} MiB", ram)
        return Resolution([], f"{label} needs {need_mb} MiB but is limited to {ram} MiB", ram)
    if need_mb:
        fits = [d for d in current if d.total_mb >= need_mb]
        if not fits:
            return Resolution([], f"{label} needs {need_mb} MiB, more than {_names(current)} can hold", ram)
        current = fits
    return Resolution(sorted(current, key=lambda d: d.index), None, ram)


def _over_budget(layers, need_mb: int | None) -> str | None:
    """The first layer whose VRAM budget the job's estimate exceeds. An unknown estimate is
    never read as zero: with a budget set it refuses too."""
    for subject, kind, pl in layers:
        budget = pl.vram_budget_mib if pl and ENFORCED[kind]["vram_budget"] else None
        if budget is None:
            continue
        if need_mb is None:
            return f"{subject} has a graphics memory budget of {budget} MiB, but this job's memory need is unknown"
        if need_mb > budget:
            return f"{subject} has a graphics memory budget of {budget} MiB, but this job needs {need_mb} MiB"
    return None


def _conflict(pinned, subject, allowed, own_card: bool, label: str) -> str:
    """'<earlier layer> is limited to X, but <this layer> ...' naming both cards."""
    p_subject, p_allowed = pinned
    if own_card:
        runs = "its engine" if p_subject == label else label
        return f"{p_subject} is limited to {_names(p_allowed)}, but {runs} runs on {_names(allowed)}"
    return f"{p_subject} is limited to {_names(p_allowed)}, but {subject} is limited to {_names(allowed)}"
