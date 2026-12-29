// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Dock

// A login code waiting in the pill. The code itself is never shown; Copy consumes it.
RowLayout {
    id: row
    property int labelPx: 14
    property int subPx: 12
    readonly property bool hasPill: typeof Pill !== "undefined" && Pill !== null
    spacing: 10

    PillGlyph {
        Layout.alignment: Qt.AlignVCenter
        svgPath: "M14.5 4a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11zM10.5 13.5 4 20v-3"
        color: Theme.accent
    }
    Text {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        objectName: "pillCodeLabel"
        text: row.hasPill && Pill.copyFailed ? qsTr("Could not copy")
              : row.hasPill && Pill.appName !== "" ? qsTr("Code from %1").arg(Pill.appName) : qsTr("Login code")
        Accessible.role: Accessible.StaticText
        Accessible.name: text
        textFormat: Text.PlainText
        elide: Text.ElideRight
        font.family: Theme.fontStack
        font.pixelSize: row.labelPx
        font.weight: Font.DemiBold
        color: Theme.text
    }
    Rectangle {
        objectName: "pillCodeCopy"
        Layout.alignment: Qt.AlignVCenter
        height: 28
        width: copyLbl.implicitWidth + 20
        radius: 14
        color: Theme.accent
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Copy login code")
        Accessible.onPressAction: if (row.hasPill) Pill.copyCode(Pill.itemId)
        Text {
            id: copyLbl
            anchors.centerIn: parent
            text: qsTr("Copy")
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: row.subPx
            font.weight: Font.DemiBold
            color: Theme.accentText
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: if (row.hasPill) Pill.copyCode(Pill.itemId)
        }
    }
}
