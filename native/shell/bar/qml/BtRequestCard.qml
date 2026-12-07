// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A pairing question from a Bluetooth device (confirm a code, type a PIN, allow a connection).
// Shared by the network menu and the sound menu, so both ask the same way.
Rectangle {
    id: card
    readonly property string fontFamily: Theme.fontStack
    visible: Bluetooth.requestKind !== 0
    width: parent ? parent.width : 320
    height: visible ? cardCol.implicitHeight + 24 : 0
    radius: 10
    color: Theme.raised
    border.width: 1
    border.color: Theme.stroke
    Accessible.role: Accessible.Dialog
    Accessible.name: cardTitle.text
    // The safe answer has the focus: Return or Space on an unexpected request never pairs.
    onVisibleChanged: if (visible) Qt.callLater(function () { cardCancel.forceActiveFocus() })
    Column {
        id: cardCol
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: 12
        spacing: 8
        Text {
            id: cardTitle
            textFormat: Text.PlainText  // a device chooses its own name
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: Theme.text
            font.family: card.fontFamily; font.pixelSize: 13; font.weight: Font.DemiBold
            text: {
                switch (Bluetooth.requestKind) {
                case 1: return qsTr("Pair with %1?").arg(Bluetooth.requestDevice)
                case 2: case 3: return qsTr("Enter this code on %1").arg(Bluetooth.requestDevice)
                case 4: return qsTr("Enter the PIN for %1").arg(Bluetooth.requestDevice)
                case 5: return qsTr("Enter the passkey for %1").arg(Bluetooth.requestDevice)
                case 6: return qsTr("Allow %1 to connect?").arg(Bluetooth.requestDevice)
                default: return ""
                }
            }
        }
        Text {
            visible: Bluetooth.requestKind === 1 || Bluetooth.requestKind === 2 || Bluetooth.requestKind === 3
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: Bluetooth.requestCode.length === 6 ? Bluetooth.requestCode.slice(0, 3) + " " + Bluetooth.requestCode.slice(3) : Bluetooth.requestCode
            color: Theme.text
            font.family: card.fontFamily; font.pixelSize: 26; font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Code %1").arg(Bluetooth.requestCode.split("").join(" "))
        }
        Text {
            visible: Bluetooth.requestKind === 1
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: Theme.textSecondary
            font.family: card.fontFamily; font.pixelSize: 11
            text: qsTr("Make sure the same code is showing on the device.")
        }
        PillField {
            id: pinField
            visible: Bluetooth.requestKind === 4 || Bluetooth.requestKind === 5
            width: parent.width
            numeric: Bluetooth.requestKind === 5
            placeholder: Bluetooth.requestKind === 5 ? qsTr("Passkey") : qsTr("PIN")
            actionName: qsTr("Pair")
            onSubmitted: function (t) { Bluetooth.respond(true, t); pinField.clear() }
            onEscaped: Bluetooth.cancelPairing()
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 8
            Rectangle {
                id: cardCancel
                objectName: "btRequestCancel"
                width: 96; height: 28; radius: 14
                color: cancelTap.pressed ? Theme.pressed : cancelTap.containsMouse || activeFocus ? Theme.hover : "transparent"
                border.width: 1; border.color: Theme.stroke
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: Bluetooth.requestKind === 6 ? qsTr("Don't allow") : qsTr("Cancel")
                Accessible.onPressAction: Bluetooth.cancelPairing()
                Keys.onReturnPressed: Bluetooth.cancelPairing()
                Keys.onSpacePressed: Bluetooth.cancelPairing()
                Text { anchors.centerIn: parent; text: parent.Accessible.name; color: Theme.text; font.family: card.fontFamily; font.pixelSize: 12; font.weight: Font.Medium }
                Rectangle { anchors.fill: parent; anchors.margins: -2.5; radius: height / 2; color: "transparent"; border.width: 1.5; border.color: Theme.text; opacity: parent.activeFocus ? 0.45 : 0 }
                MouseArea { id: cancelTap; anchors.fill: parent; hoverEnabled: true; onClicked: Bluetooth.cancelPairing() }
            }
            Rectangle {
                id: cardDefault
                visible: Bluetooth.requestKind === 1 || Bluetooth.requestKind === 6
                width: 96; height: 28; radius: 14
                color: Theme.text
                opacity: okTap.pressed ? 0.7 : 1
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: Bluetooth.requestKind === 6 ? qsTr("Allow") : qsTr("Pair")
                Accessible.onPressAction: Bluetooth.respond(true)
                Keys.onReturnPressed: Bluetooth.respond(true)
                Keys.onSpacePressed: Bluetooth.respond(true)
                Rectangle { anchors.fill: parent; anchors.margins: -2.5; radius: height / 2; color: "transparent"; border.width: 1.5; border.color: Theme.text; opacity: parent.activeFocus ? 0.45 : 0 }
                Text { anchors.centerIn: parent; text: parent.Accessible.name; color: Theme.ground; font.family: card.fontFamily; font.pixelSize: 12; font.weight: Font.DemiBold }
                MouseArea { id: okTap; anchors.fill: parent; onClicked: Bluetooth.respond(true) }
            }
        }
    }
}
