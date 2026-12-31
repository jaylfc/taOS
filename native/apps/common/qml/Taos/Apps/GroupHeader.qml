// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import Taos.Style 1.0

// The head of a group in a list: an arrow, the name in the group's colour and the count. Pressing it opens and
// closes the group (`open`, `onOpenChanged`); the list under it binds its visibility to that. A heading for a screen reader.
C.AbstractButton {
    id: root
    property string title: ""
    property int count: 0
    property string countText: ""
    readonly property string displayedCount: countText !== "" ? countText : String(count)
    property bool open: true
    property color groupColor: Look.textSecondary
    readonly property bool touch: Look.phoneRoom(Window.width)

    implicitWidth: 312
    implicitHeight: touch ? Look.minHit : 28
    TouchTarget {}
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    text: title
    Accessible.role: Accessible.Heading
    Accessible.name: title + ", " + displayedCount
    Accessible.description: open ? qsTr("Open. Press to close.") : qsTr("Closed. Press to open.")
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    onClicked: open = !open

    background: Rectangle {
        radius: Look.radiusControl
        color: root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Behavior on color { ColorAnimation { duration: Look.fast; easing.type: Look.ease } }
    }
    contentItem: Item {
        Glyph {
            id: arrow
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            name: "chevron-down"
            rotation: root.open ? 0 : -90
            size: 14
            stroke: 2.1
            color: Look.textTertiary
            Behavior on rotation { NumberAnimation { duration: Look.fast; easing.type: Look.ease } }
        }
        TaosText {
            anchors.left: arrow.right
            anchors.leftMargin: 8
            anchors.right: number.left
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            text: root.title
            elide: Text.ElideRight
            font.pixelSize: Look.line
            font.weight: Font.DemiBold
            color: root.groupColor
        }
        TaosText {
            id: number
            anchors.right: parent.right
            anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: root.displayedCount
            tabular: true
            font.pixelSize: Look.small
            font.weight: Font.Medium
            color: Look.textTertiary
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
