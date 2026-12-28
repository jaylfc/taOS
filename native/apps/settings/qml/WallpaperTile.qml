// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// One wallpaper of the row: the picture alone, ringed when chosen. `badge` writes a word on it (Follow theme).
FocusScope {
    id: tile
    property string title: ""
    property string detail: ""
    property string picture: ""
    property string badge: ""
    property bool chosen: false
    property color backdrop: Look.ground
    signal chose()
    activeFocusOnTab: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: title
    Accessible.description: detail
    Accessible.checked: chosen
    Accessible.onPressAction: chose()
    Keys.onReturnPressed: chose()
    Keys.onSpacePressed: chose()

    Rectangle { anchors.fill: parent; radius: Look.radius10; color: Look.control }
    Image {
        anchors.fill: parent
        source: tile.picture
        sourceSize.width: 320
        sourceSize.height: 180
        fillMode: Image.PreserveAspectCrop
        clip: true             // a crop paints outside its box
        asynchronous: true
    }
    CornerCaps { radius: Look.radius10; color: tile.backdrop; bottomLeft: true; bottomRight: true }
    Rectangle {
        visible: tile.badge !== ""
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 4 }
        width: Math.min(parent.width - 8, words.implicitWidth + 14)
        height: words.implicitHeight + 4
        radius: height / 2
        color: Look.surface
        TaosText {
            id: words
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width - 10)
            text: tile.badge
            elide: Text.ElideRight
            font.pixelSize: Look.small
        }
    }
    Rectangle {
        anchors { fill: parent; margins: -4 }
        radius: Look.radius10 + 4
        color: "transparent"
        border.width: tile.chosen ? 2 : 0
        border.color: Look.accent
    }
    Rectangle {
        anchors { fill: parent; margins: -7 }
        radius: Look.radius10 + 7
        color: "transparent"
        border.width: tile.activeFocus ? 2 : 0
        border.color: Look.focusRing
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: { tile.forceActiveFocus(); tile.chose() }
    }
}
