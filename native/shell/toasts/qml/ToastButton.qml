// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// A button on a toast: an app's action, Reply, or (from the controller) Approve and Deny. `style` primary fills
// with the accent, danger draws in the danger colour, plain is outlined.
Rectangle {
    id: b
    property string text: ""
    property string style: ""
    property string accessibleName: text
    signal activated()

    readonly property bool primary: style === "primary"
    readonly property bool danger: style === "danger"
    implicitWidth: Math.max(64, label.implicitWidth + 24)
    implicitHeight: 28
    radius: height / 2
    color: primary ? (tap.pressed ? Theme.accentDim : Theme.accent)
                   : tap.pressed ? Theme.pressed : (tap.containsMouse || activeFocus ? Theme.hover : Theme.raised)
    border.width: primary ? 0 : 1
    border.color: danger ? Theme.danger : Theme.hairline
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.focusable: true
    // Disabled while its answer is on the way (the model refuses a second one too).
    opacity: enabled ? 1 : 0.5
    Accessible.onPressAction: if (b.enabled) b.activated()
    Keys.onReturnPressed: if (b.enabled) b.activated()
    Keys.onEnterPressed: if (b.enabled) b.activated()
    Keys.onSpacePressed: if (b.enabled) b.activated()
    Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 120 } }

    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: height / 2
        color: "transparent"
        border.width: 2
        border.color: Theme.focusRing
        visible: b.activeFocus
    }
    Text {
        id: label
        anchors.centerIn: parent
        width: Math.min(implicitWidth, b.width - 16)
        elide: Text.ElideRight
        text: b.text
        textFormat: Text.PlainText
        color: b.primary ? Theme.accentText : b.danger ? Theme.danger : Theme.text
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize - 1
        font.weight: Font.DemiBold
        Accessible.ignored: true
    }
    MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: b.activated() }
}
