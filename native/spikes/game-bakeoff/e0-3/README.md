# Game bakeoff E0-3 spike

Throwaway programs for task E0-3: the same small 3D scene in a Qt WebEngine
view under our compositor, measured against the Godot export from G0-2.
Excluded from all taOS builds; built and run standalone for the spike only.

## Files

- `scene.html` - the small 3D scene (plain WebGL, no external libraries)
- `viewer.qml` - Qt Quick WebEngine view loading `scene.html`
- `main.cpp` - minimal Qt application entry point
- `scene.qrc` - Qt resource bundle containing `scene.html`
- `CMakeLists.txt` - standalone spike build (Qt 6.8 + QtWebEngine required)
- `measure_frame_time.py` - captures frame-time samples and reports statistics
- `run_headless.sh` - launches the viewer under a private headless sway session

## Build

Qt 6.8 with the WebEngine module is required (it is not installed on the
development host, so this cannot be built here):

```text
cmake -S native/spikes/game-bakeoff/e0-3 -B build -G Ninja \
    -DCMAKE_PREFIX_PATH=<qt6-install-dir>
cmake --build build -j4
```

## Run

Under a private headless compositor (per HOST-SAFETY.md):

```text
./run_headless.sh ./build/spike-e0-3 $PWD/runtime 20
```

Then collect frame-time samples with:

```text
python3 measure_frame_time.py --viewer ./build/spike-e0-3 \
    --scene-dir native/spikes/game-bakeoff/e0-3 \
    --runtime-dir $PWD/runtime --duration 20
```

## Licences

- Spike code (all files above): AGPL-3.0-or-later, same as the taOS tree
- `scene.html`: plain WebGL, no third-party code; no licence obligation
- Qt 6 (build dependency): commercial or LGPL-3.0/GPL-3.0 (see
  https://doc.qt.io/qt-6/licensing.html); QtWebEngine specifically is
  commercial or LGPL-3.0 (GPL also offered), which places no condition on
  creators' games
- sway (compositor): MIT