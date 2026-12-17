# E0-4 spike: Qt Quick 3D first-person slice

What: first-person movement (WASD, mouse drag look) in a small level with
rigid-body physics, rendered with Qt Quick 3D and its Qt Quick 3D Physics
module, inside a TaosWindow built from the shared taOS components
(`native/qt/style` Taos.Style, `native/apps/common/qml` Taos.Apps).

How to build (standalone; this directory is excluded from the native build):

    cmake -S native/spikes/game-bakeoff/e0-4 -B build/e0-4 -DCMAKE_PREFIX_PATH=<Qt 6 dir with Quick3D>
    cmake --build build/e0-4 -j2
    QT_QPA_PLATFORM=offscreen ./build/e0-4/taos-spike-e0-4

Prerequisites: Qt 6.8 or later with QtQuick3D and QtQuick3DPhysics. These
modules are not installed on this host, so the spike could not be compiled or
run here; see docs/native/game-bakeoff-e0-4.md for the measurement method and
the results that are available without running it.

Licences of everything the spike uses:

- taOS shared components (Taos.Style, Taos.Apps, TaosWindow): AGPL-3.0-or-later
- Qt Quick 3D: commercial or GPL-3.0 only, no LGPL
- Qt Quick 3D Physics: commercial or GPL-3.0; bundles PhysX SDK 4.1.2 under BSD-3-Clause
- Spike code: AGPL-3.0-or-later, like the rest of the repository

Report: docs/native/game-bakeoff-e0-4.md
