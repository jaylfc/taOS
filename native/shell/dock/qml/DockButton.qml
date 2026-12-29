// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The pill button of the Customise screen (Reset, Undo, Done) and of the dock's panels.
Rectangle {
    id: b
    property string text
    property string spoken: text
    property bool primary: false
    property bool destructive: false   // it ends something: filled with the danger colour
    signal clicked()
    width: label.implicitWidth + 30
    height: 34
    radius: 17
    color: destructive ? Theme.danger : primary ? Theme.accent : (m.containsMouse ? Theme.pressed : Theme.hover)
    border.width: activeFocus || (destructive && m.containsMouse) ? 2 : 0
    border.color: primary || destructive ? Theme.text : Theme.focusRing
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: spoken
    Accessible.focusable: true
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Keys.onSpacePressed: clicked()
    Text {
        id: label
        anchors.centerIn: parent
        text: b.text
        color: b.destructive ? Theme.dangerText : b.primary ? Theme.accentText : Theme.text
        font.family: Theme.fontStack
        font.pixelSize: 14
        font.weight: Font.DemiBold
    }
    MouseArea { id: m; anchors.fill: parent; hoverEnabled: true; onClicked: b.clicked() }
}
