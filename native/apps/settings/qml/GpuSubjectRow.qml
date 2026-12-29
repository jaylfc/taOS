// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One app, engine, model or app group in the list: its name, what it is, where it runs now. Opens its settings.
C.AbstractButton {
    id: row
    property var item: ({})
    width: parent ? parent.width : 400
    implicitHeight: 56
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.Button
    Accessible.name: (item.name || "") + ", " + (item.kindLabel || "") + ", " + (item.summary || "")
    Keys.onReturnPressed: clicked()
    Keys.onSpacePressed: clicked()

    background: Item {
        Rectangle {
            anchors { fill: parent; leftMargin: 6; rightMargin: 6; topMargin: 2; bottomMargin: 2 }
            radius: Look.radiusRow
            color: row.down ? Look.selection : (row.hovered ? Look.hover : "transparent")
            border.width: row.visualFocus ? 2 : 0
            border.color: Look.focusRing
        }
        Rectangle { x: 18; width: parent.width - 36; height: 1; color: Look.hairline; visible: row.y > 0 }
    }
    contentItem: RowLayout {
        anchors { fill: parent; leftMargin: 18; rightMargin: 18 }
        spacing: 14
        Glyph { name: "cpu"; size: 20; stroke: 2 }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            TaosText { Layout.fillWidth: true; text: row.item.name || ""; font.weight: Font.DemiBold; elide: Text.ElideRight }
            TaosText {
                Layout.fillWidth: true
                text: row.item.kindLabel || ""
                font.pixelSize: Look.line
                color: Look.textSecondary
                elide: Text.ElideRight
            }
        }
        TaosText {
            Layout.maximumWidth: row.width * 0.45
            text: row.item.summary || ""
            color: Look.textSecondary
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignRight
        }
        Glyph { name: "chevron-right"; size: 14; stroke: 2; color: Look.textTertiary }
    }
}
