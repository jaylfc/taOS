// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One channel in the list: its kind, and its state in words.
C.AbstractButton {
    id: root
    property var row: ({})
    property bool selected: false
    property bool compact: false

    TouchTarget {}
    implicitHeight: Math.max(Look.minHit, lines.implicitHeight + 2 * Look.space2)
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: row.kind + ", " + row.agent + ", " + row.state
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
            name: root.row.kind || ""
            glyph: "message"
            offline: root.row.enabled === false
        }
        ColumnLayout {
            id: lines
            Layout.fillWidth: true
            spacing: 0
            TaosText {
                Layout.fillWidth: true
                text: root.row.kind
                elide: Text.ElideRight
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                text: root.row.state
                elide: Text.ElideRight
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
        }
        Glyph { visible: root.compact; Layout.rightMargin: 10; name: "chevron-right"; size: 16; color: Look.textTertiary }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
