// SPDX-License-Identifier: AGPL-3.0-or-later
// Which line is which, in words: the first is the first series colour.
import QtQuick
import Taos.Apps 1.0

Row {
    id: root
    objectName: "legend"
    property var words: []
    spacing: Look.space3
    Accessible.role: Accessible.StaticText
    Accessible.name: words.join(", ")
    Repeater {
        model: root.words
        Row {
            required property var modelData
            required property int index
            spacing: Look.space1 + 2
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: Look.space2; height: Look.space2; radius: width / 2
                color: index === 0 ? Look.chart1 : Look.chart2
            }
            TaosText { text: modelData; font.pixelSize: Look.small; color: Look.textTertiary }
        }
    }
}
