// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One right the person may switch on before approving. Readable in the accessibility tree (name and whether it
// is on) with no action there: like Approve, only a person's pointer or keys change it. The state is called
// `on`, not `checked`, so that nothing can set it on the control's behalf.
Item {
    id: s
    property string text: ""
    property bool on: false
    signal toggled(bool value)

    function flip() { if (s.enabled) s.toggled(!s.on) }

    implicitHeight: 28
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.name: text
    Accessible.checkable: true
    Accessible.checked: on
    Accessible.focusable: true
    Keys.onSpacePressed: s.flip()
    Keys.onReturnPressed: s.flip()
    Keys.onEnterPressed: s.flip()

    Text {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        text: s.text
        textFormat: Text.PlainText
        color: Theme.text
        font.family: Theme.fontStack
        font.pixelSize: 14
        Accessible.ignored: true
    }
    Rectangle {
        id: track
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: 40
        height: 24
        radius: 12
        color: s.on ? Theme.accent : Theme.track
        border.width: 1
        border.color: s.on ? Theme.accent : Theme.stroke
        Rectangle {
            width: 18
            height: 18
            radius: 9
            y: 3
            x: s.on ? parent.width - width - 3 : 3
            color: s.on ? Theme.accentText : Theme.dark ? Theme.text : Theme.surface
            border.width: s.on || Theme.dark ? 0 : 1
            border.color: Theme.stroke
            Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: -3
            radius: height / 2
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: s.activeFocus
        }
    }
    MouseArea { anchors.fill: parent; onClicked: { s.forceActiveFocus(Qt.MouseFocusReason); s.flip() } }
}
