# E0-1 spike: ten fixed agent tasks (G0-4)

This directory holds throwaway spike programs, excluded from builds. They
implement the ten fixed agent tasks of G0-4, run on three 3D engines with the
same local-lane model, the same larger model, and the same check gate.

## The ten fixed agent tasks

Each task is a headless structured edit to a game scene. An agent performs the
edit; the check gate inspects the resulting scene file and passes or fails the
task.

1. Add a pickup to the level — gate: scene contains an object of type `pickup`.
2. Change the level grid size — gate: `level.grid` equals the new value.
3. Add a menu screen — gate: scene contains an object of type `menu`.
4. Add a player spawn point — gate: scene contains an object of type `player_start`.
5. Recolour an object — gate: the target object's `color` equals the new value.
6. Add a light — gate: scene contains an object of type `light`.
7. Add an interactive door — gate: object of type `door` with `interactive == true`.
8. Change gravity — gate: `scene.gravity` equals the new value.
9. Add an enemy spawn — gate: scene contains an object of type `enemy_spawn`.
10. Add a HUD score display — gate: object of type `hud` with `element == score`.

## Models

Same two models across every engine:
- local-lane model: the free lane model configured for the lane
- larger model: the Sonnet-class model configured for the lane

Exact model IDs are read from the lane config at run time; this spike does not
hard-code them.

## Check gate

One check gate, identical semantics on every engine: after the agent edits the
scene, the gate reads the scene file and asserts the criterion for the task.
Pass rate = tasks passed / 10, per model, per engine.

## Engine drivers (throwaway, excluded from builds)

- `godot/harness.gd` — Godot headless driver (GDScript, `godot --headless`)
- `threejs/harness.js` — three.js driver (node, reads/writes a scene JSON)
- `qtquick3d/harness.qml` — Qt Quick 3D driver (QML, `qmlscene`)

Each driver runs the ten tasks against one model and prints a TAP-style result
plus a final `N/10` pass rate. Not runnable in this session unless the
matching engine runtime is installed.

## Licences of anything used

- three.js: MIT
- Godot: MIT
- Qt Quick 3D: GPL/LGPL or commercial (Qt)
- node: OpenJS Foundation / MIT-ish
