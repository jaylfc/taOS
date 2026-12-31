// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.QuickSettings

// A round tile of the phone's panel, a short word below it. A tap switches it (or does what it says, for one that is
// no switch); press and hold opens its page. By keyboard: Enter or Space, and Shift with either for the page.
Item {
    id: tile
    property string name: ""
    property string glyph: ""
    property bool on: false
    property bool toggles: true
    property string pageName: ""        // what press and hold opens; empty: nothing
    property string statusText: on ? qsTr("On") : qsTr("Off")
    signal tapped()
    signal opened()

    height: 84
    activeFocusOnTab: true
    Accessible.role: toggles ? Accessible.CheckBox : Accessible.Button
    Accessible.name: name
    Accessible.description: toggles ? statusText : ""
    Accessible.checkable: toggles
    Accessible.checked: toggles && on
    Accessible.focusable: true
    Accessible.onPressAction: tapped()
    Accessible.onToggleAction: tapped()
    Keys.onPressed: function (e) {
        if (e.key !== Qt.Key_Return && e.key !== Qt.Key_Enter && e.key !== Qt.Key_Space) return
        e.accepted = true
        if (e.isAutoRepeat) return
        if (!(e.modifiers & Qt.ShiftModifier)) tapped()
        else if (pageName !== "") opened()
    }

    Rectangle {
        id: circle
        anchors.horizontalCenter: parent.horizontalCenter
        y: 3
        width: 56
        height: 56
        radius: width / 2
        color: tile.on ? Theme.accent : Theme.track
        QsGlyph { anchors.centerIn: parent; name: tile.glyph; color: tile.on ? Theme.accentText : Theme.text; size: 22 }
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: finger.pressed ? Theme.pressed : "transparent"
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: -3
            radius: width / 2
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: tile.activeFocus
        }
    }
    Text {
        id: word
        anchors.top: circle.bottom
        anchors.topMargin: 5
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        text: tile.name
        textFormat: Text.PlainText
        color: Theme.text
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize - 1
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 10
        maximumLineCount: 1
        elide: Text.ElideRight
        Accessible.ignored: true
    }
    Item {   // press and hold, for somebody who cannot: its own named control on the word
        objectName: tile.objectName + "-page"
        anchors.fill: word
        visible: tile.pageName !== ""
        Accessible.role: Accessible.Button
        Accessible.name: tile.pageName
        Accessible.onPressAction: tile.opened()
    }
    MouseArea {
        id: finger
        anchors.fill: parent
        pressAndHoldInterval: 450
        onClicked: tile.tapped()
        onPressAndHold: function (m) { if (tile.pageName !== "") tile.opened(); else m.accepted = false }
    }
}
