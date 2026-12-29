// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The pill button of the Customise screen (Reset, Undo, Done).
Rectangle {
    id: b
    property string text
    property string spoken: text
    property bool primary: false
    signal clicked()
    width: label.implicitWidth + 30
    height: 34
    radius: 17
    color: primary ? Theme.accent : (m.containsMouse ? Theme.pressed : Theme.hover)
    border.width: activeFocus ? 2 : 0
    border.color: primary ? Theme.text : Theme.focusRing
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
        color: b.primary ? Theme.accentText : Theme.text
        font.family: Theme.fontStack
        font.pixelSize: 14
        font.weight: Font.DemiBold
    }
    MouseArea { id: m; anchors.fill: parent; hoverEnabled: true; onClicked: b.clicked() }
}
