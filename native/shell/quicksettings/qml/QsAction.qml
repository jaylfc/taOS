// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.QuickSettings

// One button of the rows of four: an icon over a short label, lit while it is on.
Item {
    id: act
    property string label: ""
    property string glyph: ""
    property bool checkable: false
    property bool on: false
    signal clicked()
    width: 84
    height: 66
    activeFocusOnTab: true
    readonly property color ink: on ? Theme.accentText : Theme.text

    Accessible.role: checkable ? Accessible.CheckBox : Accessible.Button
    Accessible.name: label
    Accessible.checkable: checkable
    Accessible.checked: on
    Accessible.focusable: true
    Accessible.onPressAction: act.clicked()
    Accessible.onToggleAction: act.clicked()
    Keys.onReturnPressed: act.clicked()
    Keys.onEnterPressed: act.clicked()
    Keys.onSpacePressed: act.clicked()

    Rectangle {
        anchors.fill: parent
        radius: Theme.radius(16)
        color: act.on ? Theme.accent : (area.containsMouse ? Theme.hover : Theme.track)
        Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 150 } }
    }
    Rectangle { anchors.fill: parent; radius: Theme.radius(16); color: Theme.pressed; visible: area.pressed }
    Rectangle {
        anchors.fill: parent; anchors.margins: act.on ? -3 : 0
        radius: Theme.radius(act.on ? 19 : 16)
        color: "transparent"
        border.width: 2; border.color: Theme.focusRing
        visible: act.activeFocus
    }
    Column {
        anchors.centerIn: parent
        spacing: 7
        QsGlyph { anchors.horizontalCenter: parent.horizontalCenter; name: act.glyph; color: act.ink }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: act.label; color: act.ink
            font.family: Theme.fontStack; font.pixelSize: Theme.fontSize - 1
            Accessible.ignored: true
        }
    }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: act.clicked() }
}
