### Fixed

- A new device can now pair without being signed in: creating a pair request and
  polling it no longer answer 401. These two calls were documented as public but
  never were.

### Changed

- A pair request belongs to the device that made it: a device without a sign-in
  sends `poll_secret_sha256` when creating and `X-Taos-Pair-Secret` when polling.
  Only signed-in screens are told which request a Decision is about.

- Because anyone on the network can now raise a pair request, one address may
  raise 3 in 10 minutes, and device names with control or formatting characters
  are refused.
- Scope of small devices: an `embedded` device answers ordinary questions only.
  Pairing, grants, gates, project creation and other system questions are
  answered from a signed-in screen.
