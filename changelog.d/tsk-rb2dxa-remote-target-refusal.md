### Fixed

- The Store no longer installs a docker or pip app on the controller when a
  cluster worker was picked as the target. Those backends can only install on
  the controller today, so a non-local target is now refused up front with
  HTTP 409 (reason target_not_supported) and the message "<app> can only be
  installed on this controller for now". Nothing is installed, no row is
  recorded, and the install progress entry ends failed with the same message.
  LXC on a registered incus remote and rkllama installs are unchanged.
