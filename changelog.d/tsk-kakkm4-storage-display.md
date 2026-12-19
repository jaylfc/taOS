### Fixed

- **Storage display: show primary home capacity, local as cache (#tsk-25ufvd)** — phone and desktop storage views now show the signed-in person's primary home capacity and free space as the headline ("8.1 TB free on <home name>") with this device's cache use in small print, instead of the phone reporting the home's full capacity as local storage. New GET /api/storage/summary route returns the caller's own primary home (null when none, last known values with reachable: false when unreachable) plus local cache usage.
