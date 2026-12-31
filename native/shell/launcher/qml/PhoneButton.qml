// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// A round button of the phone's home page: a word on glass, as high as a finger.
Item {
    id: b
    property string text: ""
    signal pressed()
    implicitWidth: Math.max(Style.space(96), word.implicitWidth + Style.space(36))
    implicitHeight: Style.space(48)
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.focusable: true
    Accessible.onPressAction: b.pressed()

    Glass { anchors.fill: parent; radius: height / 2; kind: "translucent" }
    Rectangle { anchors.fill: parent; radius: height / 2; color: area.lit ? Style.surface : "transparent" }
    Text {
        id: word
        anchors.centerIn: parent
        text: b.text
        color: Style.text
        font.family: Style.fontStack
        font.pixelSize: Style.fontSize + 1
        font.weight: Font.Medium
        Accessible.ignored: true
    }
    HoverArea { id: area; anchors.fill: parent; onClicked: b.pressed(); Accessible.ignored: true }
}
