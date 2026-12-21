// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The dock's glass: tint, veil and hairline (the bar menus' recipe; the compositor adds blur and shadow). One strip in
// the dividers and gaps styles, one per zone in the pills style. The outer corners flatten where the dock is attached.
Item {
    id: glass
    readonly property bool dark: Theme.variant !== "light"
    readonly property int r: Math.round(Dock.radius * Theme.radiusScale)
    readonly property bool flatBottom: Dock.attached && Dock.position === "bottom"
    readonly property bool flatLeft: Dock.attached && Dock.position === "left"
    readonly property bool flatRight: Dock.attached && Dock.position === "right"
    Rectangle {
        anchors.fill: parent
        topLeftRadius: glass.flatLeft ? 0 : glass.r
        bottomLeftRadius: glass.flatLeft || glass.flatBottom ? 0 : glass.r
        topRightRadius: glass.flatRight ? 0 : glass.r
        bottomRightRadius: glass.flatRight || glass.flatBottom ? 0 : glass.r
        color: Theme.dockSurface === "solid" ? Theme.ground : Theme.dockSurface === "raised" ? Theme.surface
               : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, glass.dark ? 0.86 : 0.90)
        border.width: Theme.borderWidth
        border.color: Theme.dockSurface === "raised" ? Theme.bevelDark : Theme.glassStroke
    }
    Rectangle {
        visible: Theme.dockSurface === "translucent"
        anchors.fill: parent
        radius: glass.r
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.glassVeil }
            GradientStop { position: 1.0; color: Qt.rgba(Theme.glassVeil.r, Theme.glassVeil.g, Theme.glassVeil.b, Theme.glassVeil.a * 0.22) }
        }
    }
}
