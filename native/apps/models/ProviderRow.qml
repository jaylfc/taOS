// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One provider in the list: mark, name, one line, and its state as a glyph.
C.AbstractButton {
    id: root
    property var row: ({})
    property bool selected: false
    property bool compact: false
    readonly property bool bad: row.state === "bad"

    TouchTarget {}
    implicitHeight: Math.max(Look.minHit, compact ? 58 : 52)
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: row.title + ", " + row.words + (row.state === "off" || bad || row.state === "idle"
                                                      ? "" : ", " + stateName())
    Accessible.selected: selected
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Keys.onDownPressed: nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
    Keys.onUpPressed: nextItemInFocusChain(false).forceActiveFocus(Qt.BacktabFocusReason)

    function stateName() {
        return row.state === "ok" ? qsTr("answering") : row.state === "slow" ? qsTr("slow") : qsTr("not checked")
    }

    background: Rectangle {
        radius: Look.radiusRow
        color: root.selected ? Look.selection : root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
    }
    contentItem: RowLayout {
        spacing: Look.space3
        ProviderMark { Layout.leftMargin: 10; mark: root.row.mark; size: root.compact ? 42 : 34 }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            TaosText {
                Layout.fillWidth: true
                text: root.row.title
                elide: Text.ElideRight
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                text: root.row.words
                elide: Text.ElideRight
                font.pixelSize: Look.small
                color: root.bad ? Look.danger : Look.textSecondary
            }
        }
        Glyph {
            Layout.rightMargin: root.compact ? 0 : 10
            name: root.row.state === "ok" ? "check-circle" : root.row.state === "bad" || root.row.state === "slow" ? "alert"
                  : root.row.state === "unknown" ? "info" : "pause"
            size: 16
            color: root.row.state === "ok" ? Look.success : root.row.state === "bad" ? Look.danger
                   : root.row.state === "slow" ? Look.warning : Look.textTertiary
        }
        Glyph { visible: root.compact; Layout.rightMargin: 10; name: "chevron-right"; size: 16; color: Look.textTertiary }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
