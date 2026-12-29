// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// A one-line event: an all-day bar, or a line of a month cell.
C.AbstractButton {
    id: root
    required property var event
    property bool filled: false
    property bool selected: false
    readonly property color tone: Look.hue(event.hue)
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    padding: 0
    Accessible.role: Accessible.Button
    Accessible.name: event.name
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()

    background: Rectangle {
        radius: 6
        color: root.filled ? Look.tint(root.tone, root.hovered || root.selected ? 0.32 : 0.22)
             : root.hovered || root.selected ? Look.hover : "transparent"
        border.width: root.visualFocus || root.selected ? 2 : 0
        border.color: Look.focusRing
    }
    contentItem: Item {
        Rectangle {
            id: dot
            x: 5
            anchors.verticalCenter: parent.verticalCenter
            width: root.filled ? 3 : 7
            height: root.filled ? parent.height - 8 : 7
            radius: width / 2
            color: Look.hue(root.event.hue)
        }
        TaosText {
            anchors { left: dot.right; leftMargin: 5; right: time.left; rightMargin: 4; verticalCenter: parent.verticalCenter }
            text: root.event.title
            elide: Text.ElideRight
            font.pixelSize: Look.small
            font.weight: root.filled ? Font.DemiBold : Font.Medium
        }
        TaosText {
            id: time
            anchors { right: parent.right; rightMargin: 5; verticalCenter: parent.verticalCenter }
            visible: !!root.event.short && root.width > 130
            width: visible ? implicitWidth : 0
            text: root.event.short || ""
            tabular: true
            font.pixelSize: Look.caption
            color: Look.textSecondary
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
