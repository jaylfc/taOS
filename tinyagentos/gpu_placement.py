"""GPU placement values: which cards a subject may use, and its RAM cap.

A placement is stored per subject (kind app, engine or model, plus its id).
It names the GPUs the subject is allowed on, as GPU UUIDs or indexes, or the
string ``"any"``, an optional RAM limit in MiB (``None`` is no cap) and an
optional graphics memory (VRAM) budget in MiB: a job whose estimate exceeds
it is refused at admission. No stored row means ``"any"`` and no limits.

This module is pure: the record, its validation and the resolver the arbiter
uses to ask "which cards may X use". Persistence is in
``gpu_placement_store``.
"""

from __future__ import annotations

from dataclasses import dataclass

from tinyagentos.gpu_probe import GpuDevice

KINDS = ("app", "engine", "model")
ANY = "any"


class PlacementError(ValueError):
    """A placement value was malformed."""


@dataclass(frozen=True)
class GpuPlacement:
    """Placement for one subject.

    ``gpus`` is ``"any"`` or a non-empty tuple of tokens. A token is a GPU
    UUID, or an index written as digits (``"0"``, ``"1"``).
    """

    kind: str
    subject_id: str
    gpus: str | tuple[str, ...] = ANY
    ram_limit_mib: int | None = None
    vram_budget_mib: int | None = None

    @property
    def is_any(self) -> bool:
        return self.gpus == ANY

    def allowed_devices(self, devices: list[GpuDevice]) -> list[GpuDevice]:
        """The cards of *devices* this subject may use, in index order.

        A pinned subject whose cards are not present gets an empty list: it
        is never widened to "any" behind the owner's back.
        """
        if self.is_any:
            return sorted(devices, key=lambda d: d.index)
        tokens = set(self.gpus)
        return sorted(
            (d for d in devices if d.uuid in tokens or str(d.index) in tokens),
            key=lambda d: d.index,
        )

    def may_use(self, device: GpuDevice) -> bool:
        return bool(self.allowed_devices([device]))

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "id": self.subject_id,
            "gpus": self.gpus if self.is_any else list(self.gpus),
            "ram_limit_mib": self.ram_limit_mib,
            "vram_budget_mib": self.vram_budget_mib,
        }


def default_placement(kind: str, subject_id: str) -> GpuPlacement:
    """The placement of a subject with no stored row: any card, no RAM cap."""
    return GpuPlacement(kind=kind, subject_id=subject_id)


def make_placement(
    kind: str,
    subject_id: str,
    gpus: object = ANY,
    ram_limit_mib: int | None = None,
    vram_budget_mib: int | None = None,
) -> GpuPlacement:
    """Validate and build a :class:`GpuPlacement`. Raises :class:`PlacementError`."""
    if kind not in KINDS:
        raise PlacementError(f"kind must be one of {KINDS}, got {kind!r}")
    if not isinstance(subject_id, str) or not subject_id.strip():
        raise PlacementError("subject id must be a non-empty string")
    return GpuPlacement(
        kind=kind,
        subject_id=subject_id,
        gpus=_normalise_gpus(gpus),
        ram_limit_mib=_normalise_ram(ram_limit_mib),
        vram_budget_mib=_positive_mib(vram_budget_mib, "vram_budget_mib"),
    )


def _normalise_gpus(gpus: object) -> str | tuple[str, ...]:
    if gpus is None or gpus == ANY:
        return ANY
    if isinstance(gpus, (str, int)) and not isinstance(gpus, bool):
        gpus = [gpus]
    if not isinstance(gpus, (list, tuple)) or not gpus:
        raise PlacementError('gpus must be "any" or a non-empty list of cards')
    tokens: list[str] = []
    for item in gpus:
        if isinstance(item, bool) or not isinstance(item, (str, int)):
            raise PlacementError(f"bad GPU token {item!r}")
        token = str(item).strip()
        if not token or token == ANY or (token.isdigit() and int(token) < 0):
            raise PlacementError(f"bad GPU token {item!r}")
        if token not in tokens:
            tokens.append(token)
    return tuple(tokens)


def _normalise_ram(value: object) -> int | None:
    return _positive_mib(value, "ram_limit_mib")


def _positive_mib(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise PlacementError(f"{field} must be a positive integer or null")
    return value
