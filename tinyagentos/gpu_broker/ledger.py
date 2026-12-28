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
    holder: dict[str, str] = field(default_factory=dict)        # card uuid -> job id
    reserved: dict[str, int] = field(default_factory=dict)      # card uuid -> MiB
    engines: dict[str, tuple[str, str | None]] = field(default_factory=dict)  # engine -> (state, job)
    wanting: dict[str, list[str]] = field(default_factory=dict)  # waiting job -> card uuids
    job_card: dict[str, str] = field(default_factory=dict)      # job -> card it holds
    aging: dict[str, tuple[int, bool]] = field(default_factory=dict)  # job -> (band seen, past max wait)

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
