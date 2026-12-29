// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The rounded card that holds rows.
Rectangle {
    id: root
    default property alias rows: column.data
    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + 4
    radius: Look.heading
    color: Look.card
    ColumnLayout {
        id: column
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 2
                  leftMargin: 16; rightMargin: 16 }
        spacing: 0
    }
}
