# Game bake-off E0-3: route A frame-time and stability

## Scope

The same small 3D scene rendered in a Qt WebEngine view under our compositor,
on the phone and on a Pi, compared against the reference export from G0-2.
Measures: frame time and stability of route A (Qt WebEngine view).

## Method

A single small 3D scene (`native/spikes/game-bakeoff/e0-3/scene.html`, plain
WebGL, no third-party libraries) is loaded in a Qt WebEngine view
(`viewer.qml`) under a private headless sway compositor
(`run_headless.sh`). The scene renders a rotating textured cube with per-frame
timing via `performance.now()` and reports `frame-time|<ms>|<fps>|<stable>`
through console messages captured by `measure_frame_time.py`.

The measurement tool samples frame times for a fixed duration (default 20 s)
and reports: sample count, mean, min, max, p95, standard deviation, frames
over the 60 fps budget (16.67 ms), and a stability verdict (stable if
stddev under 2 ms and under 1% of frames exceed the budget).

The identical scene is rendered in the reference export from G0-2 on the same
devices for comparison. Frame time and stability are compared route A versus
the G0-2 export, on phone-class and Pi-class hardware.

## Numbers

No frame-time numbers could be collected on this machine.

Environment constraints (verified on the development host):

- Qt 6.8.2 core libraries are installed, but **QtWebEngine is not installed**
  (no headers, no shared objects, no pkg-config entry). The spike program
  cannot be built here.
- No GPU or DRM device (`/dev/dri` absent), so no hardware-accelerated
  rendering is possible even if QtWebEngine were present.
- The headless sway compositor starts but cannot initialise its renderer
  without a DRM device (`drmGetDevices2 failed`).
- No phone-class or Pi-class hardware is available on this host.

All measurements are therefore deferred to a machine with QtWebEngine
development files, a GPU, and access to phone-class or Pi-class devices.

## Licences

- Spike code (`native/spikes/game-bakeoff/e0-3/`): AGPL-3.0-or-later, same as
  the taOS tree.
- `scene.html`: plain WebGL, no third-party code; no licence obligation.
- Qt 6 / QtWebEngine (build and run dependency): commercial or LGPL-3.0
  (GPL also offered); QtWebEngine places no condition on creators' games
  (https://doc-snapshots.qt.io/qtwebengine/qtwebengine-licensing.html).
- sway compositor (test host): MIT.
- Python 3 (measurement tool): PSF.

## Verdict

Route A cannot be validated on current hardware; QtWebEngine is not installed
and no GPU is available, so no frame-time numbers could be collected and the
route remains unproven pending a suitable test machine.