### Added

- GPU queue: a job is never admitted onto a card another worker has under a VRAM lease. Admission asks the cluster manager about the card's lease before it starts a job; a leased card reads as busy, so the job waits with `blocked` and the queue event names the lease (`card X is reserved for a VRAM claim until <time>`). When the lease is released, expires or is force-released the queue is woken and the job is admitted on the first card that is free. A VRAM claim never stops a job already running on the card: it takes the card's per-card lock across its grant and refuses instead (tsk-4orsmy).

### Changed

- GPU queue: admission re-checks a card's lease under the card's per-card lock, so a lease that lands while a job is waiting for that lock is seen and the job waits rather than starting on a leased card. A request cancelled while it waits on the lock no longer leaves the card's lock held (tsk-4orsmy).
