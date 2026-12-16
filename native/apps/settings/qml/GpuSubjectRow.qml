// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Style 1.0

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

    background: Rectangle {
        color: row.down ? TaosStyle.selection : (row.hovered ? TaosStyle.raised : "transparent")
        border.width: row.visualFocus ? 2 : 0
        border.color: TaosStyle.focusRing
        Behavior on color { ColorAnimation { duration: TaosStyle.reduceMotion ? 0 : 120 } }
        Rectangle {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 }
            height: 1
            color: TaosStyle.hairline
        }
    }
    contentItem: RowLayout {
        anchors { fill: parent; leftMargin: 16; rightMargin: 12 }
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Txt { Layout.fillWidth: true; text: row.item.name || ""; elide: Text.ElideRight; wrapMode: Text.NoWrap; Accessible.ignored: true }
            Txt {
                Layout.fillWidth: true
                text: row.item.kindLabel || ""
                font.pixelSize: TaosStyle.smallSize
                color: TaosStyle.textSecondary
                wrapMode: Text.NoWrap
                Accessible.ignored: true
            }
        }
        Txt {
            Layout.maximumWidth: row.width * 0.45
            text: row.item.summary || ""
            color: TaosStyle.textSecondary
            elide: Text.ElideRight
            wrapMode: Text.NoWrap
            horizontalAlignment: Text.AlignRight
            Accessible.ignored: true
        }
        Icon { name: "back"; rotation: 180; size: 14; color: TaosStyle.textTertiary }
    }
}
