#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-kwin-wallpaper with no monitor: kscreen-doctor then never answers (measured on KWin 6.3.6). The wallpaper
# program has to start all the same: an update restarts it while the monitor sleeps and goes back to the old version
# when it does not come up.
set -u
. "$(dirname "$0")/lib.sh"

# prepare DIR: the script with stand-ins for the programs it calls. The drawing program writes its arguments to DIR/drawn.
prepare() {
    mkdir -p "$1/bin" "$1/person"
    cp "$KWIN_DIR/wallpaper/taos-kwin-wallpaper" "$1/bin/"
    printf '#!/bin/sh\necho "$@" >"%s/drawn"\n' "$1" >"$1/bin/taos-kwin-swaybg"
    printf '#!/bin/sh\n[ ! -e "%s/no-monitor" ] || exec sleep 60\ncat "%s/screens.json"\n' "$1" "$1" >"$1/bin/kscreen-doctor"
    printf '#!/bin/sh\necho "{\\"variant\\": \\"dark\\"}"\n' >"$1/bin/taos-theme"
    # the picture file is named after the size it was asked for
    printf '#!/bin/sh\nf="%s/$5.png"; : >"$f"; echo "$f"\n' "$1" >"$1/bin/taos-wallpaper"
    chmod 755 "$1"/bin/*
    echo '{"outputs":[{"enabled":true,"currentModeId":"1","modes":[{"id":"1","size":{"width":3840,"height":1200}}]}]}' >"$1/screens.json"
}
run() { env -u XDG_CACHE_HOME HOME="$1/person" PATH="$1/bin:/usr/bin:/bin" timeout 20 "$1/bin/taos-kwin-wallpaper"; }

the_monitors_size_picks_the_picture() {
    local d rc; d=$(scratch); prepare "$d"
    run "$d"; cat "$d/drawn"; grep -q "/3840x1200.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}
with_no_monitor_it_still_starts() {
    local d rc; d=$(scratch); prepare "$d"; : >"$d/no-monitor"
    run "$d"; rc=$?; [ $rc -eq 0 ] || echo "not started, code $rc"
    grep -q "/3840x2160.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}
with_no_monitor_the_last_size_counts() {
    local d rc; d=$(scratch); prepare "$d"
    run "$d"; rm "$d/drawn"; : >"$d/no-monitor"
    run "$d"; cat "$d/drawn"; grep -q "/3840x1200.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}
a_damaged_note_of_the_size_is_not_used() {
    local d rc; d=$(scratch); prepare "$d"; : >"$d/no-monitor"
    mkdir -p "$d/person/.cache/taos"; echo '../../x --help' >"$d/person/.cache/taos/wallpaper-size"
    run "$d"; cat "$d/drawn"; grep -q "/3840x2160.png" "$d/drawn"; rc=$?; rm -rf "$d"; return $rc
}

check the_monitors_size_picks_the_picture the_monitors_size_picks_the_picture
check with_no_monitor_it_still_starts with_no_monitor_it_still_starts
check with_no_monitor_the_last_size_counts with_no_monitor_the_last_size_counts
check a_damaged_note_of_the_size_is_not_used a_damaged_note_of_the_size_is_not_used

two_monitors_get_per_output_pictures() {
    local d rc; d=$(scratch); prepare "$d"
    cat >"$d/screens.json" <<'EOF'
{"outputs":[
  {"name":"DP-1","enabled":true,"rotation":1,"currentModeId":"1","modes":[{"id":"1","size":{"width":3440,"height":1440}}]},
  {"name":"HDMI-A-1","enabled":true,"rotation":1,"currentModeId":"2","modes":[{"id":"2","size":{"width":1920,"height":1080}}]}
]}
EOF
    run "$d"; cat "$d/drawn"
    grep -q -- "-o \* -m fill -i $d/3440x1440.png" "$d/drawn" \
      && grep -q -- "-o DP-1 -m fill -i $d/3440x1440.png" "$d/drawn" \
      && grep -q -- "-o HDMI-A-1 -m fill -i $d/1920x1080.png" "$d/drawn"
    rc=$?; rm -rf "$d"; return $rc
}

rotated_monitor_swaps_width_and_height() {
    local d rc; d=$(scratch); prepare "$d"
    cat >"$d/screens.json" <<'EOF'
{"outputs":[
  {"name":"DP-2","enabled":true,"rotation":2,"currentModeId":"1","modes":[{"id":"1","size":{"width":1920,"height":1080}}]}
]}
EOF
    run "$d"; cat "$d/drawn"
    grep -q -- "-o DP-2 -m fill -i $d/1080x1920.png" "$d/drawn"
    rc=$?; rm -rf "$d"; return $rc
}

state_symlink_points_at_active_picture() {
    local d rc link target; d=$(scratch); prepare "$d"
    env -u XDG_CACHE_HOME XDG_STATE_HOME="$d/state" HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" timeout 20 "$d/bin/taos-kwin-wallpaper"
    link="$d/state/taos/current-wallpaper"
    [ -L "$link" ] && target=$(readlink -f "$link") && [ "$target" = "$d/3840x1200.png" ]
    rc=$?; rm -rf "$d"; return $rc
}

ten_quick_live_changes_leave_no_extra_swaybg() {
    local d rc pid count i; d=$(scratch); prepare "$d"
    mkdir -p "$d/cfg/taos" "$d/state" "$d/pids"
    # Stand-in swaybg that stays alive like real swaybg, records its args and pid, and cleans up on SIGTERM.
    cat >"$d/bin/taos-kwin-swaybg" <<EOF
#!/usr/bin/env python3
import os, signal, sys, time
with open("$d/drawn", "a", encoding="utf-8") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
pf = f"$d/pids/{os.getpid()}.pid"
with open(pf, "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
def bye(_s, _f):
    try: os.unlink(pf)
    except OSError: pass
    sys.exit(0)
signal.signal(signal.SIGTERM, bye)
signal.signal(signal.SIGINT, bye)
while True:
    time.sleep(10)
EOF
    # Stand-in taos-theme that reads the wallpaper id written to appearance.json.
    cat >"$d/bin/taos-theme" <<EOF
#!/bin/sh
wp=\$(sed -n 's/.*"wp": *"\\([^"]*\\)".*/\\1/p' "$d/cfg/taos/appearance.json" 2>/dev/null | head -n 1)
[ -n "\$wp" ] || wp=neural
echo "{\\"variant\\": \\"dark\\", \\"wallpaper\\": \\"\$wp\\"}"
EOF
    # Stand-in taos-wallpaper that encodes both id and size in the filename.
    cat >"$d/bin/taos-wallpaper" <<EOF
#!/bin/sh
f="$d/\${6:-neural}-\$5.png"; : >"\$f"; echo "\$f"
EOF
    chmod 755 "$d/bin/taos-kwin-swaybg" "$d/bin/taos-theme" "$d/bin/taos-wallpaper"

    echo '{"wp": "w0"}' >"$d/cfg/taos/appearance.json"
    env -u XDG_CACHE_HOME XDG_CONFIG_HOME="$d/cfg" XDG_STATE_HOME="$d/state" XDG_RUNTIME_DIR="$d/run" \
        TAOS_WALLPAPER_OVERLAP_S=0.35 HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" \
        "$d/bin/taos-kwin-wallpaper" &
    pid=$!
    # Wait for initial swaybg
    for _ in $(seq 1 40); do [ -s "$d/drawn" ] && break; sleep 0.05; done
    # 10 rapid atomic appearance.json updates
    for i in $(seq 1 10); do
        printf '{"wp": "w%d"}\n' "$i" >"$d/cfg/taos/appearance.json.tmp"
        mv -f "$d/cfg/taos/appearance.json.tmp" "$d/cfg/taos/appearance.json"
        sleep 0.06
    done
    # Wait for final w10 to be applied and the overlap timer to retire the previous visible swaybg.
    for _ in $(seq 1 60); do
        if grep -q "w10-3840x1200.png" "$d/drawn" && [ "$(ls "$d/pids"/*.pid 2>/dev/null | wc -l)" -eq 1 ]; then
            break
        fi
        sleep 0.05
    done
    count=$(ls "$d/pids"/*.pid 2>/dev/null | wc -l)
    kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null || true
    grep -q "w10-3840x1200.png" "$d/drawn" && [ "$count" -eq 1 ] \
        && [ "$(readlink -f "$d/state/taos/current-wallpaper")" = "$d/w10-3840x1200.png" ]
    rc=$?
    [ $rc -eq 0 ] || echo "count=$count drawn=$(tail -n 3 "$d/drawn")"
    rm -rf "$d"; return $rc
}

monitor_hotplug_unplug_and_rotate_via_sighup() {
    local d rc pid; d=$(scratch); prepare "$d"
    mkdir -p "$d/cfg/taos" "$d/state" "$d/run"
    cat >"$d/bin/taos-kwin-swaybg" <<EOF
#!/usr/bin/env python3
import signal, sys, time
with open("$d/drawn", "a", encoding="utf-8") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
while True: time.sleep(10)
EOF
    chmod 755 "$d/bin/taos-kwin-swaybg"
    cat >"$d/screens.json" <<'EOF'
{"outputs":[{"name":"DP-1","enabled":true,"rotation":1,"currentModeId":"1","modes":[{"id":"1","size":{"width":3440,"height":1440}}]}]}
EOF
    env -u XDG_CACHE_HOME XDG_CONFIG_HOME="$d/cfg" XDG_STATE_HOME="$d/state" XDG_RUNTIME_DIR="$d/run" \
        TAOS_WALLPAPER_OVERLAP_S=0.15 HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" \
        "$d/bin/taos-kwin-wallpaper" &
    pid=$!
    for _ in $(seq 1 40); do [ -s "$d/drawn" ] && break; sleep 0.05; done
    # Plug in HDMI-A-1 and signal SIGHUP (as taos-kwin-bridge does on workspace.screensChanged)
    cat >"$d/screens.json" <<'EOF'
{"outputs":[
  {"name":"DP-1","enabled":true,"rotation":1,"currentModeId":"1","modes":[{"id":"1","size":{"width":3440,"height":1440}}]},
  {"name":"HDMI-A-1","enabled":true,"rotation":1,"currentModeId":"2","modes":[{"id":"2","size":{"width":1920,"height":1080}}]}
]}
EOF
    kill -HUP "$pid"
    for _ in $(seq 1 40); do grep -q -- "-o HDMI-A-1 -m fill -i $d/1920x1080.png" "$d/drawn" && break; sleep 0.05; done
    # Rotate HDMI-A-1 to portrait (rotation=2) and signal SIGHUP
    cat >"$d/screens.json" <<'EOF'
{"outputs":[
  {"name":"DP-1","enabled":true,"rotation":1,"currentModeId":"1","modes":[{"id":"1","size":{"width":3440,"height":1440}}]},
  {"name":"HDMI-A-1","enabled":true,"rotation":2,"currentModeId":"2","modes":[{"id":"2","size":{"width":1920,"height":1080}}]}
]}
EOF
    kill -HUP "$pid"
    for _ in $(seq 1 40); do grep -q -- "-o HDMI-A-1 -m fill -i $d/1080x1920.png" "$d/drawn" && break; sleep 0.05; done
    # Unplug HDMI-A-1 and signal SIGHUP
    cat >"$d/screens.json" <<'EOF'
{"outputs":[{"name":"DP-1","enabled":true,"rotation":1,"currentModeId":"1","modes":[{"id":"1","size":{"width":3440,"height":1440}}]}]}
EOF
    kill -HUP "$pid"
    for _ in $(seq 1 40); do [ "$(wc -l < "$d/drawn")" -ge 4 ] && break; sleep 0.05; done
    kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null || true
    grep -q -- "-o HDMI-A-1 -m fill -i $d/1920x1080.png" "$d/drawn" \
        && grep -q -- "-o HDMI-A-1 -m fill -i $d/1080x1920.png" "$d/drawn" \
        && ! tail -n 1 "$d/drawn" | grep -q "HDMI-A-1" \
        && tail -n 1 "$d/drawn" | grep -q -- "-o \* -m fill -i $d/3440x1440.png"
    rc=$?; [ $rc -eq 0 ] || cat "$d/drawn"; rm -rf "$d"; return $rc
}

slow_draw_does_not_flash_before_new_draws() {
    local d rc pid; d=$(scratch); prepare "$d"
    mkdir -p "$d/cfg/taos" "$d/state" "$d/run"
    # Stand-in notes when it has "drawn" after 400 ms (so an 80 ms kill would fail this test).
    cat >"$d/bin/taos-kwin-swaybg" <<EOF
#!/usr/bin/env python3
import signal, sys, time
tag = "w1" if "w1-" in " ".join(sys.argv[1:]) else "w0"
def bye(_s, _f):
    with open("$d/events", "a", encoding="utf-8") as fh:
        fh.write(f"gone {tag} {time.monotonic():.4f}\\n")
    sys.exit(0)
signal.signal(signal.SIGTERM, bye)
time.sleep(0.4)
with open("$d/events", "a", encoding="utf-8") as fh:
    fh.write(f"drawn {tag} {time.monotonic():.4f}\\n")
while True: time.sleep(10)
EOF
    cat >"$d/bin/taos-theme" <<EOF
#!/bin/sh
wp=\$(sed -n 's/.*"wp": *"\\([^"]*\\)".*/\\1/p' "$d/cfg/taos/appearance.json" 2>/dev/null | head -n 1)
[ -n "\$wp" ] || wp=w0
echo "{\\"variant\\": \\"dark\\", \\"wallpaper\\": \\"\$wp\\"}"
EOF
    cat >"$d/bin/taos-wallpaper" <<EOF
#!/bin/sh
f="$d/\${6:-w0}-\$5.png"; : >"\$f"; echo "\$f"
EOF
    chmod 755 "$d/bin/taos-kwin-swaybg" "$d/bin/taos-theme" "$d/bin/taos-wallpaper"
    echo '{"wp": "w0"}' >"$d/cfg/taos/appearance.json"
    env -u XDG_CACHE_HOME XDG_CONFIG_HOME="$d/cfg" XDG_STATE_HOME="$d/state" XDG_RUNTIME_DIR="$d/run" \
        HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" "$d/bin/taos-kwin-wallpaper" &
    pid=$!
    for _ in $(seq 1 40); do grep -q "^drawn w0 " "$d/events" 2>/dev/null && break; sleep 0.05; done
    echo '{"wp": "w1"}' >"$d/cfg/taos/appearance.json.tmp"
    mv -f "$d/cfg/taos/appearance.json.tmp" "$d/cfg/taos/appearance.json"
    for _ in $(seq 1 60); do grep -q "^gone w0 " "$d/events" 2>/dev/null && break; sleep 0.05; done
    kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null || true
    python3 - "$d/events" <<'PY'
import sys
ev = {}
for line in open(sys.argv[1]):
    k, tag, ts = line.split()
    ev[(k, tag)] = float(ts)
assert ("drawn", "w1") in ev and ("gone", "w0") in ev, ev
assert ev[("gone", "w0")] > ev[("drawn", "w1")], f"flashed: old gone before new drew: {ev}"
PY
    rc=$?; [ $rc -eq 0 ] || cat "$d/events"; rm -rf "$d"; return $rc
}

failed_reload_keeps_previous_wallpaper() {
    local d rc pid; d=$(scratch); prepare "$d"
    mkdir -p "$d/cfg/taos" "$d/state" "$d/run" "$d/pids"
    cat >"$d/bin/taos-kwin-swaybg" <<EOF
#!/usr/bin/env python3
import os, signal, sys, time
args = " ".join(sys.argv[1:])
if "bad-" in args:
    time.sleep(0.3)  # fails late: after the first look at it, before it takes over
    sys.exit(1)
pf = f"$d/pids/{os.getpid()}.pid"
with open(pf, "w", encoding="utf-8") as fh: fh.write(args)
def bye(_s, _f):
    try: os.unlink(pf)
    except OSError: pass
    sys.exit(0)
signal.signal(signal.SIGTERM, bye)
while True: time.sleep(10)
EOF
    cat >"$d/bin/taos-theme" <<EOF
#!/bin/sh
wp=\$(sed -n 's/.*"wp": *"\\([^"]*\\)".*/\\1/p' "$d/cfg/taos/appearance.json" 2>/dev/null | head -n 1)
[ -n "\$wp" ] || wp=good
echo "{\\"variant\\": \\"dark\\", \\"wallpaper\\": \\"\$wp\\"}"
EOF
    cat >"$d/bin/taos-wallpaper" <<EOF
#!/bin/sh
f="$d/\${6:-good}-\$5.png"; : >"\$f"; echo "\$f"
EOF
    chmod 755 "$d/bin/taos-kwin-swaybg" "$d/bin/taos-theme" "$d/bin/taos-wallpaper"
    echo '{"wp": "good"}' >"$d/cfg/taos/appearance.json"
    env -u XDG_CACHE_HOME XDG_CONFIG_HOME="$d/cfg" XDG_STATE_HOME="$d/state" XDG_RUNTIME_DIR="$d/run" \
        TAOS_WALLPAPER_OVERLAP_S=2 HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" \
        "$d/bin/taos-kwin-wallpaper" 2>"$d/err.log" &
    pid=$!
    # 10 s: on a busy machine the first picture and the reload take longer than two.
    for _ in $(seq 1 200); do [ "$(ls "$d/pids"/*.pid 2>/dev/null | wc -l)" -eq 1 ] && break; sleep 0.05; done
    # Trigger a failing reload: old swaybg must stay alive and daemon must keep watching.
    echo '{"wp": "bad"}' >"$d/cfg/taos/appearance.json.tmp"
    mv -f "$d/cfg/taos/appearance.json.tmp" "$d/cfg/taos/appearance.json"
    for _ in $(seq 1 200); do grep -q "keeping previous wallpaper" "$d/err.log" 2>/dev/null && break; sleep 0.05; done
    kill -0 "$pid" 2>/dev/null && [ "$(ls "$d/pids"/*.pid 2>/dev/null | wc -l)" -eq 1 ] \
        && grep -q "good-3840x1200.png" "$d/pids"/*.pid \
        && grep -q "keeping previous wallpaper" "$d/err.log" \
        && [ "$(readlink -f "$d/state/taos/current-wallpaper")" = "$d/good-3840x1200.png" ]
    rc=$?
    kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null || true
    [ $rc -eq 0 ] || cat "$d/err.log"; rm -rf "$d"; return $rc
}

own_theme_wallpaper_creates_and_removes_own_link() {
    local d rc; d=$(scratch); prepare "$d"
    : >"$d/own-bright.png"
    printf '#!/bin/sh\necho "{\\"variant\\": \\"light\\", \\"wallpaper\\": \\"\\", \\"wallpaperFile\\": \\"%s/own-bright.png\\"}"\n' "$d" >"$d/bin/taos-theme"
    chmod 755 "$d/bin/taos-theme"
    env -u XDG_CACHE_HOME XDG_STATE_HOME="$d/state" HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" timeout 20 "$d/bin/taos-kwin-wallpaper"
    [ -L "$d/state/taos/current-wallpaper-own" ] \
        && [ "$(readlink -f "$d/state/taos/current-wallpaper-own")" = "$d/own-bright.png" ] \
        && [ "$(readlink -f "$d/state/taos/current-wallpaper")" = "$d/own-bright.png" ]
    rc=$?
    if [ $rc -eq 0 ]; then
        # Switch back to built-in wallpaper: current-wallpaper-own must be removed.
        printf '#!/bin/sh\necho "{\\"variant\\": \\"dark\\", \\"wallpaper\\": \\"neural\\", \\"wallpaperFile\\": \\"\\"}"\n' >"$d/bin/taos-theme"
        chmod 755 "$d/bin/taos-theme"
        env -u XDG_CACHE_HOME XDG_STATE_HOME="$d/state" HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" timeout 20 "$d/bin/taos-kwin-wallpaper"
        [ ! -e "$d/state/taos/current-wallpaper-own" ] && [ ! -L "$d/state/taos/current-wallpaper-own" ]
        rc=$?
    fi
    rm -rf "$d"; return $rc
}

bridge_screens_changed_refuses_foreign_pid() {
    local d rc fpid; d=$(scratch)
    sleep 30 &
    fpid=$!
    echo "$fpid" >"$d/wallpaper.pid"
    python3 - "$KWIN_DIR/bridge/taos-kwin-bridge" "$d/wallpaper.pid" <<'PY'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("taos_kwin_bridge", sys.argv[1])
spec = importlib.util.spec_from_loader("taos_kwin_bridge", loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)
assert mod.signal_wallpaper_pid(sys.argv[2]) is False, "foreign pid must not be signalled"
PY
    rc=$?
    kill -0 "$fpid" 2>/dev/null || rc=1
    kill "$fpid" 2>/dev/null; wait "$fpid" 2>/dev/null || true
    rm -rf "$d"; return $rc
}

light_mode_symlink_points_at_dark_variant() {
    local d rc link target; d=$(scratch); prepare "$d"
    printf '#!/bin/sh\necho "{\\"variant\\": \\"light\\", \\"wallpaper\\": \\"neural\\"}"\n' >"$d/bin/taos-theme"
    printf '#!/bin/sh\nf="%s/$3-$5.png"; : >"$f"; echo "$f"\n' "$d" >"$d/bin/taos-wallpaper"
    chmod 755 "$d/bin/taos-theme" "$d/bin/taos-wallpaper"
    env -u XDG_CACHE_HOME XDG_STATE_HOME="$d/state" HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" timeout 20 "$d/bin/taos-kwin-wallpaper"
    link="$d/state/taos/current-wallpaper"
    grep -q "/light-3840x1200.png" "$d/drawn" \
        && [ -L "$link" ] && target=$(readlink -f "$link") && [ "$target" = "$d/dark-3840x1200.png" ]
    rc=$?; rm -rf "$d"; return $rc
}

the_lock_screen_gets_the_picture_without_the_name() {
    # The name stands in the middle of the picture, right behind the clock and the light text of the lock screen.
    local d rc link; d=$(scratch); prepare "$d"
    mkdir -p "$d/w/dune" "$d/w/dune-plain" "$d/w/old"
    printf '#!/bin/sh\necho "{\\"variant\\": \\"light\\", \\"wallpaper\\": \\"$(cat "%s/look")\\"}"\n' "$d" >"$d/bin/taos-theme"
    printf '#!/bin/sh\nf="%s/w/$6/$3-$5.jpg"; : >"$f"; echo "$f"\n' "$d" >"$d/bin/taos-wallpaper"
    chmod 755 "$d/bin/taos-theme" "$d/bin/taos-wallpaper"
    : >"$d/w/dune-plain/dark-3840x1200.jpg"
    link="$d/state/taos/current-wallpaper"
    lock_picture() {
        echo "$1" >"$d/look"
        env -u XDG_CACHE_HOME XDG_STATE_HOME="$d/state" HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" timeout 20 "$d/bin/taos-kwin-wallpaper"
        readlink -f "$link"
    }
    [ "$(lock_picture dune)" = "$d/w/dune-plain/dark-3840x1200.jpg" ] \
        && grep -q "/w/dune/light-3840x1200.jpg" "$d/drawn" \
        && [ "$(lock_picture dune-plain)" = "$d/w/dune-plain/dark-3840x1200.jpg" ] \
        && [ "$(lock_picture old)" = "$d/w/old/dark-3840x1200.jpg" ]
    rc=$?; rm -rf "$d"; return $rc
}

# The lock screen's own picture: taos-theme names it in "lockWallpaper"; "$d/look" is what it answers.
lock_stand_ins() {
    printf '#!/bin/sh\ncat "%s/look"\n' "$1" >"$1/bin/taos-theme"
    printf '#!/bin/sh\nf="%s/$6-$3.jpg"; : >"$f"; echo "$f"\n' "$1" >"$1/bin/taos-wallpaper"
    chmod 755 "$1/bin/taos-theme" "$1/bin/taos-wallpaper"
}
an_own_lock_picture_gets_its_own_link() {
    local d rc; d=$(scratch); prepare "$d"; lock_stand_ins "$d"
    draw() { env -u XDG_CACHE_HOME XDG_STATE_HOME="$d/state" HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" timeout 20 "$d/bin/taos-kwin-wallpaper"; }
    echo '{"variant": "light", "wallpaper": "dune", "lockWallpaper": "fjord"}' >"$d/look"; draw
    [ "$(readlink "$d/state/taos/current-wallpaper-lock")" = "$d/fjord-dark.jpg" ] \
        && [ "$(readlink "$d/state/taos/current-wallpaper")" = "$d/dune-dark.jpg" ] \
        && grep -q "/dune-light.jpg" "$d/drawn" \
        || { ls -l "$d/state/taos"; rm -rf "$d"; return 1; }
    echo '{"variant": "light", "wallpaper": "dune", "lockWallpaper": ""}' >"$d/look"; draw
    [ ! -L "$d/state/taos/current-wallpaper-lock" ] && [ "$(readlink "$d/state/taos/current-wallpaper")" = "$d/dune-dark.jpg" ]
    rc=$?; rm -rf "$d"; return $rc
}
only_the_lock_picture_changing_moves_the_link_and_draws_nothing_anew() {
    local d rc pid link; d=$(scratch); prepare "$d"; lock_stand_ins "$d"
    mkdir -p "$d/cfg/taos" "$d/run"
    printf '#!/bin/sh\necho x >>"%s/starts"\nexec sleep 60\n' "$d" >"$d/bin/taos-kwin-swaybg"
    link="$d/state/taos/current-wallpaper-lock"
    echo '{"variant": "dark", "wallpaper": "dune"}' >"$d/look"
    env -u XDG_CACHE_HOME XDG_CONFIG_HOME="$d/cfg" XDG_STATE_HOME="$d/state" XDG_RUNTIME_DIR="$d/run" \
        HOME="$d/person" PATH="$d/bin:/usr/bin:/bin" "$d/bin/taos-kwin-wallpaper" 2>"$d/err.log" &
    pid=$!
    for _ in $(seq 1 200); do [ -L "$d/state/taos/current-wallpaper" ] && break; sleep 0.05; done
    change() { echo "$1" >"$d/look"; echo '{}' >"$d/cfg/taos/appearance.json.tmp"; mv -f "$d/cfg/taos/appearance.json.tmp" "$d/cfg/taos/appearance.json"; }
    change '{"variant": "dark", "wallpaper": "dune", "lockWallpaper": "fjord"}'
    for _ in $(seq 1 100); do [ -L "$link" ] && break; sleep 0.05; done
    [ "$(readlink "$link")" = "$d/fjord-dark.jpg" ]; rc=$?
    change '{"variant": "dark", "wallpaper": "dune"}'
    for _ in $(seq 1 100); do [ -L "$link" ] || break; sleep 0.05; done
    [ $rc -eq 0 ] && [ ! -L "$link" ] && [ "$(wc -l <"$d/starts")" -eq 1 ]
    rc=$?
    kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null || true
    [ $rc -eq 0 ] || { echo "link: $(readlink "$link") starts: $(wc -l <"$d/starts")"; cat "$d/err.log"; }; rm -rf "$d"; return $rc
}

check two_monitors_get_per_output_pictures two_monitors_get_per_output_pictures
check rotated_monitor_swaps_width_and_height rotated_monitor_swaps_width_and_height
check state_symlink_points_at_active_picture state_symlink_points_at_active_picture
check ten_quick_live_changes_leave_no_extra_swaybg ten_quick_live_changes_leave_no_extra_swaybg
check monitor_hotplug_unplug_and_rotate_via_sighup monitor_hotplug_unplug_and_rotate_via_sighup
check slow_draw_does_not_flash_before_new_draws slow_draw_does_not_flash_before_new_draws
check failed_reload_keeps_previous_wallpaper failed_reload_keeps_previous_wallpaper
check the_lock_screen_gets_the_picture_without_the_name the_lock_screen_gets_the_picture_without_the_name
check light_mode_symlink_points_at_dark_variant light_mode_symlink_points_at_dark_variant
check own_theme_wallpaper_creates_and_removes_own_link own_theme_wallpaper_creates_and_removes_own_link
check bridge_screens_changed_refuses_foreign_pid bridge_screens_changed_refuses_foreign_pid
check an_own_lock_picture_gets_its_own_link an_own_lock_picture_gets_its_own_link
check only_the_lock_picture_changing_moves_the_link_and_draws_nothing_anew only_the_lock_picture_changing_moves_the_link_and_draws_nothing_anew
finish
