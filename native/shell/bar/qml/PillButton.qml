// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A small outlined button for a secondary action in a menu (Rename, Try again, Done).
Rectangle {
    id: b
    property string text: ""
    property string accessibleName: text
    readonly property string fontFamily: Theme.fontStack
    signal activated()

    width: label.implicitWidth + 22
    height: 26
    radius: height / 2
    color: tap.pressed ? Theme.pressed : tap.containsMouse || activeFocus ? Theme.hover : "transparent"
    border.width: 1
    border.color: Theme.stroke
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.focusable: true
    Accessible.onPressAction: b.activated()
    Keys.onReturnPressed: b.activated()
    Keys.onEnterPressed: b.activated()
    Keys.onSpacePressed: b.activated()
    Rectangle {
        anchors.fill: parent; anchors.margins: -2.5
        radius: height / 2
        color: "transparent"
        border.width: 1.5; border.color: Theme.focusRing
        visible: b.activeFocus
    }
    Text {
        id: label
        anchors.centerIn: parent
        text: b.text
        textFormat: Text.PlainText
        color: Theme.text
        font.family: b.fontFamily; font.pixelSize: 12; font.weight: Font.Medium
        Accessible.ignored: true
    }
    MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; onClicked: b.activated() }
}
