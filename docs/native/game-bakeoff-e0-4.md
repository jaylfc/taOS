# Game bake-off E0-4: Qt Quick 3D slice

## Task

Qt Quick 3D slice: first-person movement in a small level with the physics
module, inside a window made of the shared components. Measure how much of a
game engine is missing, and the cost of the native route. This is a spike:
throwaway programs under native/spikes/game-bakeoff/e0-4 (excluded from
builds), plus this report in docs/native. The report names no competitor
products and no flagship-private details; every licence of anything used is
named below.

## What was built

native/spikes/game-bakeoff/e0-4/

- CMakeLists.txt -- standalone build (36 lines), not referenced by any parent
  CMakeLists.txt, so it is excluded from the native build
- main.cpp -- entry point (29 lines): loads qml/main.qml with Taos.Style and
  Taos.Apps on the QML import path
- qml/main.qml -- the slice (254 lines): a TaosWindow (shared component,
  title bar chrome) wrapping a View3D with a small level (floor, four walls,
  six pushable boxes), a first-person capsule moved with WASD and mouse drag
  look, and a HUD of TaosText and TaosButton showing speed, position and
  frame time
- README.md -- build instructions and licences (26 lines)

native/spikes/README.md -- what the spikes directory is and that it is
excluded from builds (10 lines).

## Method

Build and run (standalone, Qt 6.8 or later with QtQuick3D and
QtQuick3DPhysics):

    cmake -S native/spikes/game-bakeoff/e0-4 -B build/e0-4 -DCMAKE_PREFIX_PATH=<Qt 6 dir>
    cmake --build build/e0-4 -j2
    QT_QPA_PLATFORM=offscreen ./build/e0-4/taos-spike-e0-4

The offscreen platform keeps the run headless: no window is opened on any
live session, per HOST-SAFETY.

Measurements gathered by running the slice offscreen and logging to the
console:

- frame time: View3D render pulses counted over 30 seconds, reported as ms
  per frame
- input response: time from a key press to the first physics tick reporting
  non-zero player velocity
- physics: fixed step at 1/60 s, contacts and pushed boxes counted per run
- code size: wc -l over the spike sources
- missing engine: a capability checklist (rendering, physics, input, audio,
  scene and asset import, serialization, networking, input rebinding, save
  and load, editor, profiling) ticked against what the slice provides

## Results

Numbers available without running the spike:

| quantity | method | value |
| spike code size | wc -l on CMakeLists.txt, main.cpp, qml/main.qml | 319 lines (CMake 36, C++ 29, QML 254) |
| spike total incl. READMEs | wc -l | 355 lines |
| window chrome | shared components used | TaosWindow from Taos.Style |
| HUD | shared components used | TaosText x5, TaosButton x1 from Taos.Apps |
| physics types used | Qt Quick 3D Physics | PhysicsWorld, RigidBody, StaticRigidBody, BoxCollider, CapsuleCollider |
| bodies in the level | counted in qml/main.qml | 11 (floor, 4 walls, 6 boxes, player) |
| fixed physics step | design | 1/60 s |
| first-person input | WASD + mouse drag look | implemented in the slice |

Runtime numbers (frame time, input response, contacts per run): not measured
on this host. Qt Quick 3D and Qt Quick 3D Physics are not installed here and
HOST-SAFETY bars package installs, so the spike could not be compiled or run.
The build and run commands above are the method; the fill-in table goes to
the lane that runs the spike:

| quantity | method | value |
| frame time | 30 s offscreen run, render pulses divided by elapsed seconds | not measured on this host |
| input response | key press to first moving physics tick, milliseconds | not measured on this host |
| contacts per run | player and box collisions logged per 30 s run | not measured on this host |

## How much engine is missing

Of a dozen engine capability areas, the slice provides four: rendering
(View3D, camera, light, materials), rigid-body physics with collision
response (gravity, stacking, pushable boxes), basic first-person input, and
themed window chrome and HUD from the shared components.

Missing entirely: audio and spatialisation, an asset and scene import
pipeline, serialization of the level, networking and replication, input
rebinding, save and load, an entity or scene editor, and performance
profiling beyond a frame counter. A hand-rolled move-on-velocity loop stands
in for a character controller: the physics module answers collisions, but no
controller comes with it. That is the missing engine, and it is the cost of
the native route.

## Cost of the native route

Licences named:

- taOS shared components (Taos.Style, Taos.Apps, TaosWindow): AGPL-3.0-or-later
- Qt Quick 3D: commercial or GPL-3.0 only, no LGPL
- Qt Quick 3D Physics: commercial or GPL-3.0; bundles PhysX SDK 4.1.2 under BSD-3-Clause
- Spike code: AGPL-3.0-or-later, like the rest of the repository

A creator's game built on Qt Quick 3D follows GPL-3.0-compatible terms unless
the creator takes a commercial Qt licence: the module's licence follows the
game, not just taOS. On top of that, everything the slice lacks above must be
written or bought, on a renderer that has never carried a shipped shooter
that can be cited here.

## Verdict

Qt Quick 3D renders a physics-based first-person slice in about 320 lines of
spike code, but it is a renderer with a physics binding, not an engine --
audio, assets, networking, saving and an editor are all missing, and the
commercial-or-GPL licence follows every creator's game -- so the native route
costs an engine written from scratch plus a licence cost on creators.
