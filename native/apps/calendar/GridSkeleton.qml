// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// Shapes of a week while it loads.
Item {
    id: root
    objectName: "cal.loading"
    Accessible.role: Accessible.StaticText
    Accessible.name: qsTr("Loading your calendar")
    Row {
        anchors { fill: parent; margins: Look.space4; leftMargin: 64 }
        spacing: Look.space3
        Repeater {
            model: 7
            delegate: Column {
                required property int index
                width: (parent.width - 6 * Look.space3) / 7
                spacing: Look.space3
                Skeleton { width: 40; height: 36; anchors.horizontalCenter: parent.horizontalCenter }
                Item { width: 1; height: 24 + (index * 37) % 120 }
                Skeleton { width: parent.width; height: 64 }
                Item { width: 1; height: 40 + (index * 53) % 90 }
                Skeleton { width: parent.width; height: 48; visible: index % 2 === 0 }
            }
        }
    }
}
