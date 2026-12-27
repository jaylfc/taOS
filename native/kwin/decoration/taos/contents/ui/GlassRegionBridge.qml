// SPDX-License-Identifier: AGPL-3.0-or-later
// Loaded dynamically through a Loader in main.qml so the decoration still loads
// cleanly (without blur) if the compiled C++ plugin is absent.
import QtQuick
import org.taos.kwin.glassregion 1.0

GlassRegion {
    id: shape
}
