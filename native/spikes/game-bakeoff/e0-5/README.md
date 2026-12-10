# E0-5 spike: Shape panel driving a live scene

Throwaway spike (excluded from builds). Compares two scene runtimes behind
the same small Shape panel (outline + properties).

## Layout

- `shared/scene.json` - initial scene data.
- `shared/protocol.md` - tiny JSON WebSocket protocol.
- `qml/ShapePanel.qml` - runtime-agnostic QML panel (outline + properties).
- `qml/run.qml` - standalone QML window that loads the panel.
- `native-runtime/` - native scene runtime + bridge script.
- `web-canvas/` - web-canvas runtime + Node bridge + panel page.

## Run the web-canvas path (measured here)

```sh
cd native/spikes/game-bakeoff/e0-5/web-canvas
node bridge.mjs
# open http://127.0.0.1:9877
```

Protocol round-trip measurement (no browser needed):

```sh
cd native/spikes/game-bakeoff/e0-5/web-canvas
node measure.mjs
```

## Run the native-runtime path (requires a local engine binary)

```sh
# from this directory, with a local engine binary on PATH:
# <engine-binary> --path native-runtime
# then point the QML panel at ws://127.0.0.1:9876
```

The QML panel can be launched with a Qt 6 QML runtime:

```sh
qml6 qml/run.qml ws://127.0.0.1:9876   # native runtime bridge
qml6 qml/run.qml ws://127.0.0.1:9877   # web-canvas bridge
```

## Licences

- The native scene runtime project files and script in the native-runtime folder are
  authored for this spike; the referenced engine is MIT-licensed.
- The vendored WebGL module in the web-canvas folder is a symlink to an
  existing vendored copy in this repo (MIT licence, as stated in that file's header).
- Node.js (used for the bridge/measurement) is MIT-licensed.
- Qt/QML (used for the panel) is LGPL-3.0 / GPL-3.0 / commercial; this
  spike uses it as a runtime dependency only.
