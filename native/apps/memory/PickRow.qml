// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// A row that can be pressed: a mark, a name, one line, and what says it opens or is chosen.
C.AbstractButton {
    id: root
    property string title: ""
    property string detail: ""
    property string extra: ""      // small words on the right
    property string glyph: ""
    property string hue: "blue"
    property color discColor: "transparent" // an agent's own colour
    property bool selected: false
    property bool checked_: false  // one of a set of choices: a tick
    property bool choice: false
    property bool opens: false
    readonly property bool compact: Look.isCompact(Window.width)

    TouchTarget {}
    Layout.fillWidth: true
    implicitHeight: Math.max(Look.minHit, line.implicitHeight + 2 * (compact ? 10 : 8))
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: choice ? Accessible.RadioButton : Accessible.Button
    Accessible.name: title + (detail !== "" ? ", " + detail : "") + (extra !== "" ? ", " + extra : "")
    Accessible.checked: checked_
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
        id: line
        spacing: Look.space3
        Disc {
            visible: root.glyph !== ""
            Layout.leftMargin: 10
            glyph: root.glyph
            hue: root.hue
            color: root.discColor.a > 0 ? root.discColor : Look.fillHue(root.hue)
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.leftMargin: root.glyph === "" ? 10 : 0
            spacing: 0
            TaosText {
                Layout.fillWidth: true
                text: root.title
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                visible: text !== ""
                text: root.detail
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
        }
        TaosText { visible: text !== ""; text: root.extra; font.pixelSize: Look.small; color: Look.textSecondary }
        Glyph { visible: root.choice && root.checked_; Layout.rightMargin: 10; name: "check"; size: 18; stroke: 2.4
                color: Look.accent }
        Item { visible: root.choice && !root.checked_; implicitWidth: 18; Layout.rightMargin: 10 }
        Glyph { visible: root.opens; Layout.rightMargin: 10; name: "chevron-right"; size: 16
                color: Look.textTertiary }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
