// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// Something the person asked for did not work, in plain words. The close button (or a click anywhere
// on the note) dismisses it. Hidden when empty.
Rectangle {
    id: n
    property string text: ""
    readonly property string fontFamily: Theme.fontStack
    signal dismissed()

    visible: text.length > 0
    height: visible ? Math.max(lbl.implicitHeight + 16, close.height + 10) : 0
    radius: 8
    color: Theme.raised
    border.width: 1
    border.color: Theme.danger
    Accessible.role: Accessible.AlertMessage
    Accessible.name: text

    function dismiss() {
        // The button is about to disappear: hand the keyboard on so the menu keeps it.
        if (close.activeFocus) {
            var next = close.nextItemInFocusChain(true)
            if (next && next !== close) next.forceActiveFocus(Qt.TabFocusReason)
        }
        n.dismissed()
    }

    Text {
        id: lbl
        anchors { left: parent.left; right: close.left; verticalCenter: parent.verticalCenter; leftMargin: 10; rightMargin: 6 }
        wrapMode: Text.WordWrap
        text: n.text
        textFormat: Text.PlainText
        color: Theme.text
        font.family: n.fontFamily; font.pixelSize: 12
        Accessible.ignored: true
    }
    MouseArea { anchors.fill: parent; onClicked: n.dismiss() }
    Rectangle {
        id: close
        objectName: "errorNoteDismiss"
        anchors { right: parent.right; top: parent.top; rightMargin: 5; topMargin: 5 }
        width: 22
        height: 22
        radius: height / 2
        color: tap.pressed ? Theme.pressed : tap.containsMouse || activeFocus ? Theme.hover : "transparent"
        border.width: activeFocus ? 1.5 : 0
        border.color: Theme.focusRing
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Dismiss")
        Accessible.focusable: true
        Accessible.onPressAction: n.dismiss()
        Keys.onReturnPressed: n.dismiss()
        Keys.onEnterPressed: n.dismiss()
        Keys.onSpacePressed: n.dismiss()
        Repeater {
            model: [45, -45]
            Rectangle {
                required property int modelData
                anchors.centerIn: parent
                width: 11; height: 1.5; radius: 0.75
                rotation: modelData
                antialiasing: true
                color: tap.containsMouse || close.activeFocus ? Theme.text : Theme.textSecondary
            }
        }
        MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; onClicked: n.dismiss() }
    }
}
