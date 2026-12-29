// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One channel in the list: a picture of its kind, its name, and its state as a word and an icon.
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
        KindTile {
            Layout.leftMargin: 10
            size: root.compact ? 42 : 34
            kind: root.row.type || ""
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
                objectName: "stateWord"
                Layout.fillWidth: true
                text: root.row.state
                elide: Text.ElideRight
                font.pixelSize: Look.small
                color: root.row.stateKey === "attention" ? Look.text : Look.textSecondary
            }
        }
        StateGlyph { Layout.rightMargin: root.compact ? 0 : 10; stateKey: root.row.stateKey }
        Glyph { visible: root.compact; Layout.rightMargin: 10; name: "chevron-right"; size: 16; color: Look.textTertiary }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
