### Fixed

- The Store no longer installs a docker or pip app on the controller when a
  cluster worker was picked as the target. Those backends can only install on
  the controller today, so a non-local target is now refused up front with
  HTTP 409 (reason target_not_supported) and the message "<app> can only be
  installed on this controller for now". Nothing is installed, no row is
  recorded, and the install progress entry ends failed with the same message.
  LXC on a registered incus remote and rkllama installs still go to a named
  target.
- An install request with an empty `target_remote` now means this controller,
  also when the app's manifest names a default target (docker, pip, LXC and
  rkllama alike). `null` means the same. The default applies only when the
  request leaves `target_remote` out.
- For an app with no manifest, the install progress entry now ends with the real
  result: installed when it installed, and otherwise the same message as the
  answer. Before, it always ended failed with "manifest not found in registry".
