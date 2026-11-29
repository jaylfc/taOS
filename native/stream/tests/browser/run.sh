#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Pipeline check (NOT iOS): a private headless sway, a private PipeWire with a
# null sink as the default output, taos-stream at 390x844 with the REAL
# wf-recorder capture, and Playwright WebKit with the iPhone 13 device profile
# as the client. Needs sway, wf-recorder, foot, pipewire, wireplumber,
# pipewire-pulse, pactl, gst-launch-1.0, dbus-run-session and python with
# playwright (see README.md). Usage: run.sh /path/to/taos-stream
set -u
BIN=${1:?path to the taos-stream binary built with --features media}
HERE=$(cd "$(dirname "$0")" && pwd)
PY=${PYTHON:-python3}
ROOT=$(mktemp -d /tmp/tstream-browser.XXXXXX)
trap 'cleanup' EXIT
PIDS=()
cleanup() {
  "$BIN" stop >/dev/null 2>&1
  for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done
  rm -rf "$ROOT"
}
export XDG_RUNTIME_DIR=$ROOT/run XDG_STATE_HOME=$ROOT/state XDG_CONFIG_HOME=$ROOT/cfg HOME=$ROOT/home
mkdir -p "$XDG_RUNTIME_DIR" "$XDG_STATE_HOME" "$XDG_CONFIG_HOME" "$HOME"; chmod 700 "$XDG_RUNTIME_DIR"
echo > "$ROOT/sway.conf"

exec dbus-run-session -- bash -c '
set -u
BIN='"$BIN"'; HERE='"$HERE"'; PY='"$PY"'; ROOT='"$ROOT"'
pids=()
WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 sway -c $ROOT/sway.conf >$ROOT/sway.log 2>&1 & pids+=($!)
pipewire >$ROOT/pw.log 2>&1 & pids+=($!)
sleep 1
wireplumber >$ROOT/wp.log 2>&1 & pids+=($!)
pipewire-pulse >$ROOT/pp.log 2>&1 & pids+=($!)
trap "\"$BIN\" stop >/dev/null 2>&1; kill ${pids[*]} 2>/dev/null; rm -rf $ROOT" EXIT
for i in $(seq 1 50); do ls $XDG_RUNTIME_DIR/sway-ipc* >/dev/null 2>&1 && break; sleep 0.2; done
export SWAYSOCK=$(ls $XDG_RUNTIME_DIR/sway-ipc* | head -1)
export WAYLAND_DISPLAY=$(ls $XDG_RUNTIME_DIR | grep "^wayland-" | grep -v lock | head -1)
for i in $(seq 1 50); do pactl info >/dev/null 2>&1 && break; sleep 0.2; done
pactl load-module module-null-sink sink_name=taos_test >/dev/null
pactl load-module module-null-sink sink_name=taos_browser >/dev/null
pactl set-default-sink taos_test
sleep 1
echo "pipewire default sink: $(pactl get-default-sink)"
TAOS_STREAM_LOG_LEVELS=1 "$BIN" --json start --size 390x844 --fps 30 --bind auto --software > $ROOT/start.json || { cat $ROOT/start.json; exit 2; }
cat $ROOT/start.json
OUT=$(python3 -c "import json;print(json.load(open(\"$ROOT/start.json\"))[\"output\"])")
URL=$(python3 -c "import json;print(json.load(open(\"$ROOT/start.json\"))[\"url\"])")
# Something that moves, on the virtual output only.
swaymsg exec "foot -a taos-motion sh -c \"i=0; while true; do i=\\\$((i+1)); echo frame \\\$i \\\$(date +%s.%N); sleep 0.03; done\"" >/dev/null
for i in $(seq 1 30); do swaymsg "[app_id=taos-motion] move container to output $OUT" 2>/dev/null | grep -q true && break; sleep 0.2; done
# The test tone: a 440 Hz sine into the null sink, switchable.
gst-launch-1.0 -q audiotestsrc freq=440 volume=0.5 is-live=true ! audioconvert ! pulsesink device=taos_test >$ROOT/tone.log 2>&1 &
echo $! > $ROOT/tone.pid
export TONE_PID_FILE=$ROOT/tone.pid
( sleep 12; echo "sockets held by taos-stream while attached:"; ss -tulnp 2>/dev/null | grep taos-stream ) > $ROOT/ss.txt 2>&1 &
# The browser plays what it receives; into ITS OWN sink, never the one being
# captured (that is a feedback loop and an unreadable test).
PULSE_SINK=taos_browser "$PY" -I "$HERE/stream_check.py" "$URL" "$BIN"
rc=$?
cat $ROOT/ss.txt
kill $(cat $ROOT/tone.pid) 2>/dev/null
echo "server side audio levels (rms per second, before the encoder):"; grep "audio level" $XDG_RUNTIME_DIR/taos-stream/supervisor.log | grep -o "rms=[^;]*" | cut -c1-60 | tr "\n" " "; echo; tail -c 600 $XDG_RUNTIME_DIR/taos-stream/supervisor.log
echo "restored outputs after stop:"; "$BIN" --json stop; swaymsg -t get_outputs -r | grep "\"name\"" 
exit $rc
'
