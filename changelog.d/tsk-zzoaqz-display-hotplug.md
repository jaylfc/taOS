### Fixed

- Handle display hotplug properly in the taOS display engine: on a DRM connector change for an output that sway still considers active, re-apply its mode/power once, debounced. This prevents the HDMI output from staying blank after a monitor is switched off and on. Logs the re-power action. No longer requires the stopgap ~/.local/bin/taos-output-rewake udev service.
