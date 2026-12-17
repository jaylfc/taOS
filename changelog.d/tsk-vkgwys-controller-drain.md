### Added

- Controller drain endpoint: ``POST /api/system/drain`` (admin or host local token, plus the loopback stop hook) switches the controller into draining ahead of a restart -- new work gets ``503`` with ``Retry-After: 2`` and ``{"reason": "draining"}`` while in-flight requests finish normally, and ``GET /api/system/drain`` reports ``{draining, in_flight, oldest_s}``.
