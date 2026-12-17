#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Throwaway spike tool for game-bakeoff E0-3.
# Launches the Qt WebEngine viewer under a headless compositor and records
# frame-time samples reported by the scene, then prints min/mean/max/stddev
# and a stability verdict (frame drops, jitter).
# Not part of any taOS build; run standalone for the spike.
import argparse
import collections
import json
import os
import signal
import statistics
import subprocess
import sys
import time


def run(viewer_bin, scene_dir, runtime_dir, duration_s, headless):
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = runtime_dir
    if headless:
        env["WLR_BACKENDS"] = "headless"
        env["WLR_LIBINPUT_NO_DEVICES"] = "1"
    env["QT_QPA_PLATFORM"] = "wayland"

    proc = subprocess.Popen(
        [viewer_bin],
        cwd=scene_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    samples = []
    start = time.time()
    try:
        while time.time() - start < duration_s:
            line = proc.stdout.readline()
            if not line and proc.poll() is not None:
                break
            if not line:
                continue
            line = line.strip()
            # Expect lines like: frame-time|12.34|81.0|stable
            if line.startswith("frame-time|"):
                parts = line.split("|")
                try:
                    samples.append(float(parts[1]))
                except (IndexError, ValueError):
                    pass
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    return samples


def report(samples):
    if not samples:
        print("No frame-time samples collected.")
        return 1

    n = len(samples)
    mn = min(samples)
    mx = max(samples)
    mean = statistics.mean(samples)
    stdev = statistics.pstdev(samples) if n > 1 else 0.0
    target = 1000.0 / 60.0   # 60 fps budget
    drops = sum(1 for s in samples if s > target)
    p95 = sorted(samples)[int(n * 0.95) - 1] if n > 0 else 0

    print(f"samples: {n}")
    print(f"mean frame time: {mean:.2f} ms")
    print(f"min: {mn:.2f} ms, max: {mx:.2f} ms, p95: {p95:.2f} ms")
    print(f"stddev: {stdev:.2f} ms")
    print(f"frames over 60 fps budget ({target:.1f} ms): {drops} ({100.0 * drops / n:.1f}%)")
    stable = stdev < 2.0 and drops < n * 0.01
    print(f"stability: {'stable' if stable else 'unstable'}")
    return 0 if stable else 1


def main():
    ap = argparse.ArgumentParser(description="Measure frame time of the E0-3 WebEngine scene")
    ap.add_argument("--viewer", required=True, help="Path to built spike-e0-3 binary")
    ap.add_argument("--scene-dir", required=True, help="Directory containing scene.html")
    ap.add_argument("--runtime-dir", required=True, help="Private XDG_RUNTIME_DIR")
    ap.add_argument("--duration", type=float, default=20.0, help="Measurement duration in seconds")
    ap.add_argument("--no-headless", action="store_true", help="Do not force headless Wayland backend")
    args = ap.parse_args()

    samples = run(args.viewer, args.scene_dir, args.runtime_dir, args.duration, not args.no_headless)
    return report(samples)


if __name__ == "__main__":
    sys.exit(main())