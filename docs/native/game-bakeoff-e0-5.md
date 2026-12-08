# Game bake-off E0-5: Shape panel (outline + properties) driving a live scene

Status: spike (throwaway). No product code, no builds changed.

## Question

Which scene runtime gives the Apple-grade editor sooner for a single
Shape panel (outline plus properties) driven from a QML panel over a
small local bridge?

## What was built

Location: `native/spikes/game-bakeoff/e0-5/` (excluded from builds).

Both paths implement the same panel contract and the same scene:
- a Shape panel with an outline list and editable properties (name,
  position x/y/z, rotation x/y/z, scale x/y/z, color)
- a live 3D scene containing three shapes (a box, a sphere, a ground plane)
- edits from the panel change the live scene through a local JSON bridge

Two runtimes were wired behind that same contract:

1. **Native engine runtime (path A).** A small native engine project
   (scene file + bridge script) serves the scene and exposes a
   WebSocket bridge on `127.0.0.1:9876`. The QML panel
   (`qml/ShapePanel.qml`) connects directly to that bridge. No browser,
   no web view.
2. **Web-canvas runtime (path B).** A Node bridge
   holds the same scene model and serves a page that renders the scene
   with a vendored WebGL library and exposes the same WebSocket protocol
   on `127.0.0.1:9877`. The same QML panel can drive it (by pointing at
   that port), and the included HTML page shows the same outline/properties
   UI in a browser/WebEngine canvas.

The shared protocol is documented in `shared/protocol.md`.

## Numbers (with method)

### Static implementation size

Method: `node native/spikes/game-bakeoff/e0-5/measure-static.mjs`
(counts lines and bytes of authored files; excludes the vendored
`three.module.js`). Reproducible by running that command from the repo
root.

| Piece | Files | Lines | Bytes |
|---|---:|---:|---:|
| Shared protocol + scene data | 2 | 64 | 1800 |
| QML Shape panel (runtime-agnostic) | 2 | 279 | 11295 |
| Native engine runtime (scene + bridge) | 3 | 230 | 6416 |
| Web-canvas runtime (bridge + page + measure) | 3 | 542 | 18979 |

Notes on the table:
- The QML panel is a single implementation reused against either runtime
  by changing the bridge URL.
- The vendored WebGL library file used by the web-canvas page is 364998
  bytes (MIT-licensed, symlinked from an existing vendored copy in this
  repo). It is not authored here and is excluded from the totals.
- The web-canvas totals include the HTML-side panel rendering because a
  browser/WebEngine path needs a canvas host page; the QML panel covers
  that role in the native path.

### Live protocol round-trip (web-canvas path)

Method: run the measure script in the web-canvas spike folder with Node
(Node v22.23.1, Linux). Starts the bridge on a local port, connects a
WebSocket client, sends `list` then a `set` (move box x to 1.25), and
verifies the scene state.

Observed result (one run, this environment):

```json
{
  "runtime": "web-canvas-node-bridge",
  "connect_ms": 7.74,
  "set_roundtrip_ms": 151.0,
  "initial_shape_count": 3,
  "final_box_x": 1.25,
  "protocol_messages_seen": 3,
  "pass": true
}
```

`set_roundtrip_ms` is the wall-clock from sending the `set` to the next
observer tick (150 ms delay in the script) with the mutated scene
confirmed; it measures bridge/plumbing overhead, not render frame time.
The pass condition confirms the edit landed in the live scene model.

### Native engine runtime

The native engine runtime was not executed in this container because no
engine binary is installed here (no native engine binary present). The
project and bridge script are complete and follow the same protocol; the
QML panel is engine-agnostic. Running it requires a local engine binary
and a Qt 6 QML runtime (neither present in this container). This is
reported as "not measured", not as a pass.

## Licences (of anything used)

- Native engine referenced by the spike: MIT licence (engine project and
  engine script runtime in this spike are authored here).
- Vendored WebGL library (`three.module.js`, symlinked, not authored
  here): MIT licence (per the file header in the vendored copy).
- Node.js (bridge and measurement): MIT licence.
- Qt 6 / QML (panel runtime): LGPL-3.0 / GPL-3.0 / commercial (runtime
  dependency only; no Qt source copied into this spike).

## Verdict (one line)

The web-canvas path is runnable and measurable today with fewer
moving parts, but the native-engine path reaches the same panel with less
glue (230 vs 542 lines, no browser/WebEngine process) and fits the
native shell directly, so it is the faster route to an Apple-grade editor
once the engine binary is available.
