### Fixed
- App groups no longer lose their Wayland or audio socket after a reboot: a session-start health check (`taos-appgroups health`) verifies every group's session socket devices, removes the ones whose connect socket a reboot took, and re-applies the live session's Wayland device, and its audio device when the group holds the audio grant and its pulse socket is live.
