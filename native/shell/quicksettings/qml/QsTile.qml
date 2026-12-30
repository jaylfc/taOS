// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.QuickSettings

// One of the big tiles: a round icon, name and state, and an arrow to its page. Pressing the tile switches it
// when there is one thing to switch, else it opens the page; the arrow is its own target.
Item {
    id: tile
    property string title: ""
    property string subtitle: ""
    property string spoken: subtitle   // what a screen reader says where the tile has no room for it
    property bool wraps: false         // a state ("Cable unplugged") takes two lines; a name is cut short
    property string glyph: ""
    property bool active: false      // drawn lit
    property bool toggles: true      // false: the tile opens its page
    property bool checked: active    // what the switch says, when it toggles
    property bool canOpen: true
    signal toggled()
    signal opened()
    height: 62
    readonly property real corner: Theme.radius(16)

    function press() {
        if (tile.toggles) tile.toggled()
        else if (tile.canOpen) tile.opened()
    }

    Rectangle { anchors.fill: parent; radius: tile.corner; color: Theme.track }
    Rectangle { anchors.fill: parent; radius: tile.corner; color: Theme.selection; visible: tile.active }
    Rectangle {
        anchors.fill: parent; radius: tile.corner
        color: toggleMouse.pressed || openMouse.pressed ? Theme.pressed : Theme.hover
        visible: toggleMouse.containsMouse || openMouse.containsMouse
    }
    Rectangle {
        anchors.fill: parent; radius: tile.corner
        color: "transparent"
        border.width: 2; border.color: Theme.focusRing
        visible: toggleArea.activeFocus || openArea.activeFocus
    }

    Item {
        id: toggleArea
        objectName: tile.objectName + "-toggle"
        anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
        anchors.right: tile.canOpen ? openArea.left : parent.right
        activeFocusOnTab: true
        Accessible.role: tile.toggles ? Accessible.CheckBox : Accessible.Button
        Accessible.name: tile.title + ", " + tile.spoken
        Accessible.checkable: tile.toggles
        Accessible.checked: tile.toggles && tile.checked
        Accessible.focusable: true
        Accessible.onPressAction: tile.press()
        Accessible.onToggleAction: tile.press()
        Keys.onReturnPressed: tile.press()
        Keys.onEnterPressed: tile.press()
        Keys.onSpacePressed: tile.press()
        MouseArea { id: toggleMouse; anchors.fill: parent; hoverEnabled: true; onClicked: tile.press() }
    }

    Rectangle {
        id: badge
        x: 12
        anchors.verticalCenter: parent.verticalCenter
        width: 36; height: 36; radius: 18
        color: tile.active ? Theme.accent : Theme.hover
        QsGlyph { anchors.centerIn: parent; name: tile.glyph; color: tile.active ? Theme.accentText : Theme.text }
    }
    Column {
        anchors.left: badge.right; anchors.leftMargin: 12
        anchors.right: tile.canOpen ? openArea.left : parent.right
        anchors.verticalCenter: parent.verticalCenter
        Text {
            width: parent.width; elide: Text.ElideRight
            text: tile.title; textFormat: Text.PlainText; color: Theme.text
            font.family: Theme.fontStack; font.pixelSize: Theme.fontSize + 1; font.weight: Font.Bold
            Accessible.ignored: true
        }
        Text {
            objectName: tile.objectName + "-subtitle"
            width: parent.width; elide: Text.ElideRight
            wrapMode: tile.wraps ? Text.WordWrap : Text.NoWrap
            maximumLineCount: tile.wraps ? 2 : 1
            text: tile.subtitle; textFormat: Text.PlainText; color: Theme.textSecondary
            font.family: Theme.fontStack; font.pixelSize: Theme.fontSize
            Accessible.ignored: true
        }
    }

    Item {
        id: openArea
        objectName: tile.objectName + "-open"
        visible: tile.canOpen
        anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: 34
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Open %1 settings").arg(tile.title)
        Accessible.focusable: true
        Accessible.onPressAction: tile.opened()
        Keys.onReturnPressed: tile.opened()
        Keys.onEnterPressed: tile.opened()
        Keys.onSpacePressed: tile.opened()

        QsGlyph { x: 8; anchors.verticalCenter: parent.verticalCenter; name: "car"; size: 14; color: Theme.textSecondary }
        MouseArea { id: openMouse; anchors.fill: parent; hoverEnabled: true; onClicked: tile.opened() }
    }
}
