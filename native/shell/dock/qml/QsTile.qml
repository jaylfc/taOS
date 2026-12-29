// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

Rectangle {
    id: tile
    property string title: ""
    property string subtitle: ""
    property bool active: false
    property bool switchable: true    // false: a status that opens its settings, with nothing to toggle
    property bool ownSwitch: false    // true: pressing the tile opens its settings; the switch is its own target
    readonly property bool toggles: switchable && !ownSwitch
    readonly property color iconColor: active ? Theme.accentText : Theme.text
    default property alias icon: iconSlot.data
    signal toggled()
    signal opened()
    height: 58
    radius: 18
    color: active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.22) : Theme.raised
    border.width: (toggleArea.activeFocus || openArea.activeFocus) ? 2 : 1
    border.color: (toggleArea.activeFocus || openArea.activeFocus) ? Theme.focusRing
                : active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.45) : Theme.hairline

    Item {
        id: toggleArea
        anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: parent.width - (tile.ownSwitch ? 54 : 30)
        activeFocusOnTab: true
        Accessible.role: tile.toggles ? Accessible.CheckBox : Accessible.Button
        Accessible.name: tile.title + ", " + tile.subtitle
        Accessible.checkable: tile.toggles
        Accessible.checked: tile.toggles && tile.active
        Accessible.focusable: true
        Accessible.onPressAction: press()
        Keys.onReturnPressed: press()
        Keys.onEnterPressed: press()
        Keys.onSpacePressed: press()
        function press() { if (tile.toggles) tile.toggled(); else tile.opened() }

        MouseArea { anchors.fill: parent; onClicked: toggleArea.press() }

        Rectangle {
            id: badge
            anchors.left: parent.left; anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            width: 32; height: 32; radius: 16
            color: tile.active ? Theme.accent : Theme.hover
            Item { id: iconSlot; anchors.centerIn: parent; width: 18; height: 18 }
        }
        Column {
            anchors.left: badge.right; anchors.leftMargin: 8
            anchors.right: parent.right; anchors.rightMargin: 4
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Text {
                width: parent.width; elide: Text.ElideRight
                text: tile.title; color: Theme.text
                font.family: Theme.fontStack; font.pixelSize: 12; font.weight: Font.DemiBold
            }
            Text {
                width: parent.width; elide: Text.ElideRight
                text: tile.subtitle; color: Theme.textSecondary
                font.family: Theme.fontStack; font.pixelSize: 11
            }
        }
    }
    BarQml.MenuSwitch {
        visible: tile.ownSwitch
        objectName: tile.objectName + "-switch"
        anchors.right: parent.right; anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        label: tile.title
        checked: tile.active
        onToggled: tile.toggled()
    }
    Item {
        id: openArea
        visible: !tile.ownSwitch
        anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: 30
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Open %1 settings").arg(tile.title)
        Accessible.focusable: true
        Accessible.onPressAction: tile.opened()
        Keys.onReturnPressed: tile.opened()
        Keys.onEnterPressed: tile.opened()
        Keys.onSpacePressed: tile.opened()

        QsChevron { anchors.centerIn: parent; direction: 1; color: Theme.textSecondary }
        MouseArea { anchors.fill: parent; onClicked: tile.opened() }
    }
}
