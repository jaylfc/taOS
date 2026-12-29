// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// 2x2 rounded grid glyph for the Apps launcher button beside the taOS mark.
Item {
    id: glyph
    implicitWidth: 14
    implicitHeight: 14
    width: implicitWidth
    height: implicitHeight

    Grid {
        anchors.centerIn: parent
        columns: 2
        spacing: 2
        Repeater {
            model: 4
            Rectangle {
                width: 5
                height: 5
                radius: 1.5
                color: Theme.textSecondary
            }
        }
    }
}
