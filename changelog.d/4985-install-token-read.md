### Fixed

- **Server install run without `sudo` in front no longer fails at the end.**
  `scripts/install-server.sh` started by an ordinary user with passwordless or
  prompted `sudo` closes `data/` to the service account before its hardware
  check, then could not read the local token and stopped with "local auth token
  not found" although the controller had created it and was running. It now
  reads the token as the owner of `data/`. Nothing to do on upgrade: running the
  installer again finishes. The documented `curl ... | sudo sh` form was not
  affected.
