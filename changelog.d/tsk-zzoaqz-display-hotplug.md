### Fixed

- Display engine: on DRM connector change for an output that sway still considers active, re-apply its mode/power (force a modeset) once, debounced; log the event. This replaces the stopgap `~/.local/bin/taos-output-rewake` udev service, as the handler is now part of the shipped session via `exec_always /usr/local/bin/taos-output-rewake` in the sway config. Root cause: link training / modeset not re-run on reconnect in sway 1.12 + this GPU.
