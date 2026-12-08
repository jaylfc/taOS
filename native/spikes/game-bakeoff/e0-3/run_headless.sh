#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Throwaway spike helper for game-bakeoff E0-3.
# Runs the Qt WebEngine viewer under a private headless sway session.
# Not part of any taOS build; run standalone for the spike.
set -eu

VIEWER_BIN="${1:-./build/spike-e0-3}"
RUNTIME_DIR="${2:-$PWD/runtime}"
DURATION="${3:-20}"

mkdir -p "$RUNTIME_DIR"
export XDG_RUNTIME_DIR="$RUNTIME_DIR"
export WLR_BACKENDS=headless
export WLR_LIBINPUT_NO_DEVICES=1
export QT_QPA_PLATFORM=wayland

# Start headless compositor, wait for it to be ready
sway > "$RUNTIME_DIR/sway.log" 2>&1 &
SWAY_PID=$!
for i in $(seq 1 50); do
    if [ -S "$RUNTIME_DIR/wayland-0" ] || [ -S "$RUNTIME_DIR/wayland-1" ]; then
        break
    fi
    sleep 0.1
done
export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"

# Run the viewer
"$VIEWER_BIN" &
VIEWER_PID=$!
sleep "$DURATION"

# Cleanup
kill "$VIEWER_PID" 2>/dev/null || true
kill "$SWAY_PID" 2>/dev/null || true
wait 2>/dev/null || true