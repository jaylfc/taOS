// SPDX-License-Identifier: AGPL-3.0-or-later
// The one control of the open screensaver. Not drawn at all until the pointer moves or the screen is
// touched. The saver has no theme: its ground is always black, so the button is a white of its own.
import QtQuick

Item {
    id: button

    property bool shown: false
    signal activated()

    objectName: "saverClose"
    width: 60
    height: 60
    opacity: shown ? 1 : 0
    visible: opacity > 0

    Accessible.role: Accessible.Button
    Accessible.name: qsTr("Close screensaver")
    Accessible.ignored: !shown
    Accessible.onPressAction: button.activated()

    Behavior on opacity {
        NumberAnimation { duration: 180; easing.type: Easing.InOutQuad }
    }

    Rectangle {
        anchors.fill: parent
        radius: width / 2
        color: Qt.hsla(0, 0, 1, 0.14)
        border.width: Math.max(1, width / 40)
        border.color: Qt.hsla(0, 0, 1, 0.45)
        antialiasing: true
    }

    Repeater {
        model: [45, -45]
        Rectangle {
            required property int modelData
            anchors.centerIn: parent
            width: button.width * 0.42
            height: Math.max(2, button.width / 24)
            radius: height / 2
            rotation: modelData
            color: Qt.hsla(0, 0, 1, 0.9)
            antialiasing: true
        }
    }
}
