"""What the broker knows about each card right now, kept in memory.

- ``holder``: the job that holds the card (between admission and give-back).
- ``reserved``: MiB set aside on a card for the task moving in, until its engine
  is up and running (the taOStask app draws it as a reserved slice).
- ``engines``: per engine, a state the broker caused (``held`` while a job
  borrowed its card, ``loading`` while it comes back or starts, ``ready``,
  ``failed``) and the job responsible. An engine the broker never touched has
  no entry: its state is unknown, not assumed ready.
- ``wanting``: the cards each waiting job could use, for the ordering gate.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DeviceLedger:
    holder: dict[str, str] = field(default_factory=dict)  # card uuid -> job id
    reserved: dict[str, int] = field(default_factory=dict)  # card uuid -> MiB
    engines: dict[str, tuple[str, str | None]] = field(default_factory=dict)  # engine -> (state, job)
    wanting: dict[str, list[str]] = field(default_factory=dict)  # waiting job -> card uuids
    job_card: dict[str, str] = field(default_factory=dict)  # job -> card it holds
    aging: dict[str, tuple[int, bool]] = field(default_factory=dict)  # job -> (band seen, past max wait)
    app_lease: dict[str, str] = field(default_factory=dict)  # card uuid -> app id holding a lease while it holds VRAM
    app_vram: dict[str, int] = field(default_factory=dict)  # card uuid -> MiB the app holds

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

    def take_app_lease(self, dev_uuid: str, app_id: str, mb: int) -> None:
        """An app takes a lease on a card while it holds VRAM there (a render)."""
        self.app_lease[dev_uuid] = app_id
        self.app_vram[dev_uuid] = int(mb)

    def release_app_lease(self, dev_uuid: str, app_id: str) -> None:
        """Drop the app's lease on a card, only when it is still the holder."""
        if self.app_lease.get(dev_uuid) == app_id:
            self.app_lease.pop(dev_uuid, None)
            self.app_vram.pop(dev_uuid, None)
