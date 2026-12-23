// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A button of the pairing dialog. `assistivePress` false keeps the button in the accessibility tree (name,
// state, focus) but gives it no press action there: only a person's pointer or keys activate it.
Rectangle {
    id: b
    property string text: ""
    property bool primary: false
    property bool assistivePress: true
    property string hint: ""
    signal activated()

    function activate() { if (b.enabled) b.activated() }

    implicitWidth: Math.max(96, label.implicitWidth + 32)
    implicitHeight: 32
    radius: Math.round(8 * Theme.radiusScale)
    color: primary && enabled ? Theme.accent
         : tap.pressed ? Theme.pressed : (tap.containsMouse && enabled) ? Theme.hover : "transparent"
    border.width: primary && enabled ? 0 : 1
    border.color: Theme.stroke
    opacity: primary && tap.pressed ? 0.8 : 1
    activeFocusOnTab: enabled
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.description: hint
    Accessible.focusable: true
    Keys.onReturnPressed: b.activate()
    Keys.onEnterPressed: b.activate()
    Keys.onSpacePressed: b.activate()

    Component {
        id: press
        Connections {
            target: b.Accessible
            function onPressAction() { b.activate() }
        }
    }
    Loader { active: b.assistivePress; sourceComponent: press }

    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: b.radius + 3
        color: "transparent"
        border.width: 2
        border.color: Theme.focusRing
        visible: b.activeFocus
    }
    Text {
        id: label
        anchors.centerIn: parent
        text: b.text
        textFormat: Text.PlainText
        color: !b.enabled ? Theme.textTertiary : b.primary ? Theme.accentText : Theme.text
        font.family: Theme.fontStack
        font.pixelSize: 13
        font.weight: Font.DemiBold
        Accessible.ignored: true
    }
    MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; onClicked: b.activate() }
}
