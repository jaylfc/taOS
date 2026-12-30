# native/shell/display

Native display support for taOS. Reads and changes output modes and scales through
the session's compositor: swaymsg under Sway, kscreen-doctor under KWin. The
logic shared by `taos-display`, the bar and Settings lives in `taosdisplay_core`.

`makeOutputsRunner()` picks the right backend from `XDG_CURRENT_DESKTOP` and
`XDG_SESSION_DESKTOP`. The KWin backend runs `kscreen-doctor` with a clean
environment and a five second time limit.

KScreen names no maker or model, so the connector (`HDMI-A-1`) tells two screens
apart in the saved settings and stands as their name. A screen without a name is
KScreen's stand-in for "no compositor reached" and is left out. Settings hears of
screens that come and go from `swaymsg` under Sway and from Qt everywhere else.
