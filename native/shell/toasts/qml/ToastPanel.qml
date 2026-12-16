// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Toasts

// The frosted card behind a toast: the shell's glass recipe (the bar menus use the same one): a tint, a veil
// strongest at the top edge, a one pixel highlight, a hairline and a soft shadow. KWin does not blur behind layer
// surfaces here, so the tint is dense.
Item {
    id: gp
    property real radius: Math.round(14 * Theme.radiusScale)
    property bool shadow: true
    readonly property bool dark: Theme.variant !== "light"
    readonly property real tintAlpha: dark ? 0.88 : 0.92

    Rectangle {
        id: shadowSource
        anchors.fill: parent
        radius: gp.radius
        color: Theme.ground
        visible: false
        layer.enabled: true
    }
    MultiEffect {
        visible: gp.shadow
        anchors.fill: shadowSource
        source: shadowSource
        autoPaddingEnabled: true
        shadowColor: Theme.shadow
        shadowOpacity: Math.min(1, (gp.dark ? 0.55 : 0.30) * Theme.shadowStrength)
        shadowEnabled: Theme.shadowStrength > 0
        shadowBlur: 0.8
        shadowVerticalOffset: 6
    }
    Rectangle {
        anchors.fill: parent
        radius: gp.radius
        color: Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, gp.tintAlpha)
    }
    Rectangle {
        anchors.fill: parent
        radius: gp.radius
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.glassVeil }
            GradientStop { position: 1.0; color: Qt.rgba(Theme.glassVeil.r, Theme.glassVeil.g, Theme.glassVeil.b, Theme.glassVeil.a * 0.22) }
        }
    }
    Rectangle {
        height: 1
        y: 1
        x: gp.radius * 0.6
        width: Math.max(0, gp.width - gp.radius * 1.2)
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.5; color: Theme.glassHighlight }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }
    Rectangle {
        anchors.fill: parent
        radius: gp.radius
        color: "transparent"
        border.width: Theme.borderWidth
        border.color: Theme.glassStroke
    }
}
