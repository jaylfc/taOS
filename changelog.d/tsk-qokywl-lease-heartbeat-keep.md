### Fixed

- A cluster worker that misses one heartbeat window no longer silently drops the
  GPU leases on it. A long job's reservation now survives the brief offline
  blip and keeps its lease until the lease's own expiry, so the next renewal no
  longer gets 409 "lease not found or expired" while its holder believed it had
  one. A fenced controller and a hard drain still release at once; the renew
  response reports `worker_offline` while the holder is not heartbeating.
- The queue's own lease-renewal loop no longer extends a lease forever when its
  worker has gone offline. Previously the loop renewed every 200 s regardless,
  so a job on a machine that never came back held its card and hung its
  submitter indefinitely. Now the loop does not extend a lease whose worker is
  offline; the lease lapses at its own expiry, the running job is cancelled, and
  the submitter's future is resolved so it gets an answer. A brief blip that
  returns before the lapse resumes renewing as before.
- A draining (or updating, or yielded) worker no longer loses its running jobs:
  only status ``offline`` and a missing worker stop the queue from extending a
  lease, so a worker that is meant to finish its jobs before an update keeps
  them. Previously draining workers stopped being renewed and every job longer
  than the lease TTL was cancelled.
- A short outage no longer kills a job that has lease time left. While a worker
  is offline the renewal loop re-checks every 10 s (up to the lease expiry)
  instead of waiting out the full 200 s interval, so a worker that comes back
  before the expiry is renewed at once, and a lease that lapses ends the job
  right after the expiry rather than at the next full-interval look.
