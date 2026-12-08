### Fixed
- App groups no longer lose their Wayland socket after a reboot: a session-start health check (`taos-appgroups health`) verifies every group's session socket devices, re-applies the ones whose socket a reboot took, and removes stale wl-/pa- socket files no device references. The desktop session runs it at start, so the groups heal without a person doing anything.
