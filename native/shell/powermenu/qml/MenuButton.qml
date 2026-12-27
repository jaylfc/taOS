// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.PowerMenu

// One row of the menu: a sign and a word. `asking` = the next tap does it.
Rectangle {
    id: b
    property string label
    property string kind          // the sign, "" for none
    property bool asking: false
    signal activated()

    // The shell cannot import TouchTarget of native/qt/style (see frame/qml/StripButton.qml): the row itself is the target.
    height: Math.max(48, Style.space(56))
    radius: Style.radius(14)
    color: mouse.pressed ? Style.selection : Style.raised
    border.width: asking || activeFocus ? 2 : 0
    border.color: asking ? Style.danger : Style.focusRing
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: label
    Accessible.onPressAction: b.activated()
    // a key held down counts once: it must never be its own second tap
    Keys.onPressed: event => {
        if (![Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space].includes(event.key)) return
        event.accepted = true
        if (!event.isAutoRepeat) b.activated()
    }

    Row {
        anchors.centerIn: parent
        spacing: Style.space(12)
        Glyph {
            visible: b.kind.length > 0
            kind: b.kind
            ink: words.color
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            id: words
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, b.width - Style.space(24) - (b.kind.length > 0 ? 24 + Style.space(12) : 0))
            text: b.label
            elide: Text.ElideRight
            color: b.asking ? Style.danger : Style.text
            font.family: Style.fontStack
            font.pixelSize: Style.fontSize + 3
            font.weight: Font.Medium
            Accessible.ignored: true
        }
    }
    MouseArea { id: mouse; anchors.fill: parent; onClicked: b.activated(); Accessible.ignored: true }
}
