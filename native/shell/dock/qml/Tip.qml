// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// A dock tooltip: its own small surface, sized to the text. Two lines when there is a detail: the name,
// then (smaller, in the secondary colour) where the app runs. Neither line wraps; the tip takes the wider.
Rectangle {
    id: tip
    property string text: ""
    property string detail: ""
    implicitWidth: lines.implicitWidth + 18
    implicitHeight: lines.implicitHeight + 10
    radius: 7
    color: Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, 0.94)
    border.width: 1
    border.color: Theme.glassStroke
    Accessible.role: Accessible.ToolTip
    Accessible.name: detail === "" ? text : text + ", " + detail
    Column {
        id: lines
        anchors.centerIn: parent
        spacing: 1
        Text {
            id: label
            anchors.horizontalCenter: parent.horizontalCenter
            text: tip.text
            color: Theme.text
            font.family: "Inter, Noto Sans, DejaVu Sans, sans-serif"
            font.pixelSize: 12
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: tip.detail !== ""
            text: tip.detail
            color: Theme.textSecondary
            font.family: label.font.family
            font.pixelSize: label.font.pixelSize - 1
        }
    }
}
