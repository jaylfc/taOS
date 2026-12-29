// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One routine in the list: who it is for, its name, when in words, and the next
// time (for one that is off, when it last came due).
C.AbstractButton {
    id: root
    property var row: ({})
    property bool selected: false
    property bool compact: false
    readonly property string under: row.enabled === false
        ? qsTr("Last due: %1").arg(row.lastText)
        : qsTr("Next: %1").arg(row.nextText)

    TouchTarget {}
    implicitHeight: Math.max(Look.minHit, lines.implicitHeight + 2 * Look.space2)
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: row.name + ", " + row.line + ", " + under + (row.enabled === false ? ", " + qsTr("switched off") : "")
    Accessible.selected: selected
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Keys.onDownPressed: nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
    Keys.onUpPressed: nextItemInFocusChain(false).forceActiveFocus(Qt.BacktabFocusReason)

    background: Rectangle {
        radius: Look.radiusRow
        color: root.selected ? Look.selection : root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
    }
    contentItem: RowLayout {
        spacing: Look.space3
        Avatar {
            Layout.leftMargin: 10
            size: root.compact ? 42 : 34
            filled: true
            name: root.row.agentName || ""
            glyph: root.row.agentName ? "" : "clock"
            offline: root.row.enabled === false || !root.row.agentName
        }
        ColumnLayout {
            id: lines
            Layout.fillWidth: true
            spacing: 0
            TaosText {
                Layout.fillWidth: true
                text: root.row.name
                elide: Text.ElideRight
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                text: root.row.line
                elide: Text.ElideRight
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
            TaosText {
                Layout.fillWidth: true
                text: root.under
                elide: Text.ElideRight
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
        }
        Glyph { visible: root.compact; Layout.rightMargin: 10; name: "chevron-right"; size: 16; color: Look.textTertiary }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
