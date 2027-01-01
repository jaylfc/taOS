"""What the broker knows about each card right now, kept in memory.

- ``holder``: the job that holds the card (between admission and give-back).
- ``reserved``: MiB set aside on a card for the task moving in, until its engine
  is up and running (the taOStask app draws it as a reserved slice).
- ``engines``: per engine, a state the broker caused (``held`` while a job
  borrowed its card, ``loading`` while it comes back or starts, ``ready``,
  ``failed``) and the job responsible. An engine the broker never touched has
  no entry: its state is unknown, not assumed ready.
- ``wanting``: the cards each waiting job could use, for the ordering gate.
- ``job_card``: job -> card it holds
- ``aging``: job -> (band seen, past max wait)
- ``a2a_holders``: card uuid -> identity of the agent holding the card via A2A lease.
  These are real admission holders in the single ledger (taOS #4840).
- ``a2a_lease_vram``: card uuid -> MiB required by the A2A lease on that card.
- ``resident_engines``: card uuid -> (engine_name, measured_mib) for engines
  resident on the card (e.g. a chat engine) static app grants.
- ``static_grants``: card uuid -> MiB granted to static apps on that card.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DeviceLedger:
    holder: dict[str, str] = field(default_factory=dict)        # card uuid -> job id
    reserved: dict[str, int] = field(default_factory=dict)      # card uuid -> MiB
    engines: dict[str, tuple[str, str | None]] = field(default_factory=dict)  # engine -> (state, job)
    wanting: dict[str, list[str]] = field(default_factory=dict)  # waiting job -> card uuids
    job_card: dict[str, str] = field(default_factory=dict)      # job -> card it holds
    aging: dict[str, tuple[int, bool]] = field(default_factory=dict)  # job -> (band seen, past max wait)
    a2a_holders: dict[str, str] = field(default_factory=dict)  # card uuid -> identity of A2A lease holder
    a2a_lease_vram: dict[str, int] = field(default_factory=dict)  # card uuid -> required_vram_mb
    resident_engines: dict[str, tuple[str, int]] = field(default_factory=dict)  # card uuid -> (engine_name, miB)
    static_grants: dict[str, int] = field(default_factory=dict)  # card uuid -> MiB for static grants

    def hold(self, dev_uuid: str, job_id: str) -> None:
        self.holder[dev_uuid] = job_id
        self.job_card[job_id] = dev_uuid
        self.wanting.pop(job_id, None)
        self.aging.pop(job_id, None)

    def reserve(self, dev_uuid: str, mb: int) -> None:
        self.reserved[dev_uuid] = int(mb)

    def unreserve(self, dev_uuid: str) -> None:
        self.reserved.pop(dev_uuid, None)

    def engine(self, name: str, state: str | None, job_id: str | None = None) -> None:
        if state is None:
            self.engines.pop(name, None)
        else:
            self.engines[name] = (state, job_id)

    def release(self, dev_uuid: str, job_id: str) -> None:
        if self.holder.get(dev_uuid) == job_id:
            self.holder.pop(dev_uuid, None)
            self.reserved.pop(dev_uuid, None)
        self.job_card.pop(job_id, None)
        for name, (state, holder) in list(self.engines.items()):
            if holder == job_id and state == "held":
                self.engines[name] = ("unknown", None)  # never given back: say so, not "ready"

    def card_of(self, job_id: str) -> str | None:
        return self.job_card.get(job_id) or (self.wanting.get(job_id) or [None])[0]

    def add_a2a_holder(self, dev_uuid: str, identity: str, vram_mb: int) -> None:
        """Record an A2A lease holder on *dev_uuid* with *vram_mb* required."""
        self.a2a_holders[dev_uuid] = identity
        self.a2a_lease_vram[dev_uuid] = vram_mb

    def remove_a2a_holder(self, dev_uuid: str) -> None:
        """Remove an A2A lease holder from *dev_uuid*."""
        self.a2a_holders.pop(dev_uuid, None)
        self.a2a_lease_vram.pop(dev_uuid, None)

    def add_resident_engine(self, dev_uuid: str, engine_name: str, mi_b: int) -> None:
        """Record a resident engine with *mi_b* MiB on *dev_uuid*."""
        self.resident_engines[dev_uuid] = (engine_name, mi_b)

    def remove_resident_engine(self, dev_uuid: str) -> None:
        """Remove a resident engine from *dev_uuid*."""
        self.resident_engines.pop(dev_uuid, None)

    def add_static_grant(self, dev_uuid: str, mi_b: int) -> None:
        """Record a static app grant of *mi_b* MiB on *dev_uuid*."""
        self.static_grants[dev_uuid] = mi_b

    def remove_static_grant(self, dev_uuid: str) -> None:
        """Remove a static grant from *dev_uuid*."""
        self.static_grants.pop(dev_uuid, None)

    def free_mb(self, dev_uuid: str, total_mb: int) -> int:
        """Compute free MiB on *dev_uuid* given *total_mb*, subtracting all
        holders: broker jobs (reserved), A2A leases, resident engines, and
        static grants."""
        held = self.reserved.get(dev_uuid, 0)
        held += self.a2a_lease_vram.get(dev_uuid, 0)
        for _eng_name, mi_b in self.resident_engines.get(dev_uuid, ()):
            held += mi_b
        held += self.static_grants.get(dev_uuid, 0)
        return max(0, total_mb - held)
