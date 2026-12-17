// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// Desktop view glyph: four tiles in the text colour. Outlined while the desktop shows icons, filled while it
// shows the overview board, so the item reads its own state at a glance.
Item {
    id: icon
    property color color: Theme.text
    property bool on: false
    width: 18
    height: 16
    Repeater {
        model: 4
        Rectangle {
            required property int index
            x: 1.5 + (index % 2) * 8.5
            y: 0.5 + Math.floor(index / 2) * 8.5
            width: 6.5; height: 6.5
            radius: 1.75
            color: icon.on ? icon.color : "transparent"
            border.width: Theme.iconStroke
            border.color: icon.color
            Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 160 } }
        }
    }
}
