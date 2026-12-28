### Added

- Containers on a paired worker get their coding sessions collector supplied by
  the worker, after a one-time root step (`install-collector-helper.sh`).
- The worker installer installs `cryptography`. A worker shows what it still
  needs in its log and in `collector-status.json` in its state folder.
- A worker that joined in place needs its code updated to this release and its
  service restarted before the root step takes effect.
