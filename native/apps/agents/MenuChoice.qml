// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One line of the filter menu: a tick (or the line's own glyph), the words and,
// where there is one, a count. `text` holds words and count together, which is
// what a screen reader hears.
C.ItemDelegate {
    id: root
    property string label: ""
    property string countText: ""
    property string glyph: ""
    property bool on: false
    property bool choice: true            // false: a command, nothing to tick

    text: countText !== "" ? label + " " + countText : label
    implicitHeight: Look.phoneRoom(Window.width) ? Look.minHit : 34
    padding: 0
    leftPadding: Look.space2
    rightPadding: Look.space2
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.MenuItem
    Accessible.name: text
    Accessible.checkable: choice
    Accessible.checked: on
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()

    background: Rectangle {
        radius: Look.radiusControl
        color: root.down ? Look.pressed : root.hovered || root.visualFocus ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
    }
    contentItem: RowLayout {
        spacing: Look.space3
        opacity: root.enabled ? 1 : 0.45
        Glyph {
            opacity: root.glyph !== "" || root.on ? 1 : 0
            name: root.glyph !== "" ? root.glyph : "check"
            size: 16
            stroke: 2
            color: root.glyph !== "" ? Look.textSecondary : Look.accent
        }
        TaosText { Layout.fillWidth: true; text: root.label; elide: Text.ElideRight; font.weight: Font.Medium }
        TaosText { visible: root.countText !== ""; text: root.countText; tabular: true
                   font.pixelSize: Look.small; color: Look.textTertiary }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
