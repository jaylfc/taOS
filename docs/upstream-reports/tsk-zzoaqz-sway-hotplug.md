# Upstream Report Draft: taOS Display Hotplug Issue

## Title
Monitor stays blank after being switched off and on (re-power outputs on hotplug)

## Description
After a monitor is switched off and on, the HDMI output on taosdesktop (sway 1.12/swayfx, 3840x1200@120) stays blank although sway reports it active and powered. Re-powering the output (swaymsg output X power off/on) restores it.

## Root Cause Suspected
Link training / modeset not re-run on reconnect in sway 1.12 + this GPU.

When a monitor is disconnected and reconnected, the DRM connector state is restored by sway, but the link training sequence and modeset that should occur on reconnection may not be fully re-initialized. Sway considers the output "active" and "powered" (via wlr-output-power-management-v1), but the display remains blank because the link training has not been re-run and the modeset has not been forced. This is a known area of fragility in sway 1.12 when dealing with certain GPU + display combinations where the DP/HDMI link enters a power state that requires a full re-negotiation on reconnection.

## Component
taOS display engine (native/shell display component / compositor patch set)

## Fix Applied
Added taOS-native output hotplug handling in `/usr/local/bin/taos-output-rewake` that:
- Subscribes to sway output/DRM connector change events
- On connector change for an output that sway still considers active, re-applies its mode/power once, debounced (2s debounce)
- Logs the re-power action
- Integrates into the shipped session via `sway-kiosk.conf`, eliminating the need for the stopgap `~/.local/bin/taos-output-rewake`

## Status
Draft - requires confirmation from sway maintainers whether this is a sway core issue or a GPU-specific link training quirk.
