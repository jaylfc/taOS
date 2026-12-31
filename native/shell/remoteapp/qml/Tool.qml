// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick

Rectangle {
    id: b
    property string label
    property bool on: false
    property bool locked: false
    signal tapped()
    width: Math.max(62, t.implicitWidth + 26); height: 46; radius: 12
    color: on ? Theme.accent : area.pressed ? Theme.pressed : Theme.surface
    Text { id: t; anchors.centerIn: parent; text: b.label; color: b.on ? Theme.accentText : Theme.text; font.pixelSize: 15; font.weight: Font.Medium }
    Rectangle { visible: b.locked; anchors { bottom: parent.bottom; bottomMargin: 7; horizontalCenter: parent.horizontalCenter } width: 18; height: 2; radius: 1; color: b.on ? Theme.accentText : Theme.text }
    MouseArea { id: area; anchors.fill: parent; onClicked: b.tapped() }
}
