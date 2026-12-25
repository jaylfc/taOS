### Fixed

- The update no longer leaves the root-owned graceful-stop script and the
  no-drain systemd drop-in at an old version when the controller runs as an
  unprivileged service user. The controller cannot write `/usr/local/bin` or
  `/etc/systemd`, so it used to report a Permission denied and report the update
  as successful while the stop files stayed stale on every update. The update
  now hands the refresh to the root maintenance runner (the signed
  `stop-artifacts-refresh` step), and the Settings response says the stop files
  are queued for the maintenance runner. When there is no runner, the response
  says so plainly instead of a silent success.
