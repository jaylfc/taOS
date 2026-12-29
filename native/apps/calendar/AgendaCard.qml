// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One event of a day's list: its time, title and person, with its calendar's colour down the side.
C.AbstractButton {
    id: root
    required property var item
    property bool large: false
    property string prefix: "cal.agenda."
    objectName: prefix + item.key
    implicitHeight: Math.max(large ? 72 : 52, words.implicitHeight + (large ? 24 : 14))
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: item.name
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()

    background: Rectangle {
        radius: Look.radius12
        color: root.down ? Qt.tint(Look.raised, Look.pressed) : root.hovered ? Qt.tint(Look.raised, Look.hover) : Look.raised
        border.width: root.visualFocus ? 2 : 1
        border.color: root.visualFocus ? Look.focusRing : Look.hairline
        Rectangle {
            x: 1; y: 8; width: 3; height: parent.height - 16; radius: 2
            color: Look.hue(root.item.hue)
        }
    }
    contentItem: Item {
        ColumnLayout {
            id: words
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: Look.space3; rightMargin: Look.space2 }
            spacing: 2
            TaosText {
                Layout.fillWidth: true
                text: root.item.time
                tabular: true
                elide: Text.ElideRight
                font.pixelSize: root.large ? Look.small : Look.caption
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }
            TaosText {
                Layout.fillWidth: true
                text: root.item.title
                wrapMode: root.large ? Text.Wrap : Text.NoWrap
                elide: Text.ElideRight
                maximumLineCount: 2
                font.pixelSize: root.large ? Look.title : Look.small
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                visible: text !== ""
                text: [root.item.person, root.large ? root.item.email || root.item.place : ""].filter(Boolean).join(" · ")
                elide: Text.ElideRight
                font.pixelSize: root.large ? Look.small : Look.caption
                color: Look.textSecondary
            }
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
