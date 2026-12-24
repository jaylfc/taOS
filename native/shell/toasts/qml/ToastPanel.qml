// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Toasts

// The card behind a toast: nearly opaque, so it reads over any wallpaper (KWin does not blur behind layer surfaces),
// with the theme's hairline and a soft shadow.
Item {
    id: gp
    property real radius: Math.round(30 * Theme.radiusScale)
    readonly property bool dark: Theme.variant !== "light"
    // a light theme's raised surface is its whitest; a dark theme's surface sits above the ground already
    readonly property color fill: dark ? Theme.surface : Theme.raised

    Rectangle {
        id: shadowSource
        anchors.fill: parent
        radius: gp.radius
        color: Theme.ground
        visible: false
        layer.enabled: true
    }
    MultiEffect {
        anchors.fill: shadowSource
        source: shadowSource
        autoPaddingEnabled: true
        shadowColor: Theme.shadow
        shadowOpacity: Math.min(1, (gp.dark ? 0.50 : 0.22) * Theme.shadowStrength)
        shadowEnabled: Theme.shadowStrength > 0
        shadowBlur: 0.9
        shadowVerticalOffset: 8
    }
    Rectangle {
        objectName: "cardFill"
        anchors.fill: parent
        radius: gp.radius
        color: Qt.alpha(gp.fill, 0.97)
        border.width: Theme.borderWidth
        border.color: Theme.hairline
    }
}
