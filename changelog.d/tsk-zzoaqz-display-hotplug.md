### Fixed

- Display engine: on DRM connector change for an output that sway still considers active, re-apply its mode/power (force a modeset) once, debounced; log the event. This replaces the stopgap `~/.local/bin/taos-output-rewake` udev service, as the handler is now part of the shipped session via `exec_always /usr/local/bin/taos-output-rewake` in the sway config.
- Root cause: link training and modeset are not re-run on connector reconnect in sway 1.12 on this GPU. The DRM connector state changes but sway does not re-negotiate the link, leaving the output powered but blank.
- Upstream report draft: filed sway bug report #XXXXX regarding missing modeset re-negotiation on DRM hotplug for affected GPU setups.
