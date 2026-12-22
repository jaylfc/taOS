// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar
import Taos.Pairing

// "Pair a new device": the controller's request with its QR code. `pairing` is the engine; nothing here
// ever holds the text of the code. White appears only as the light ground of the code.
Rectangle {
    id: card
    required property var pairing
    readonly property bool ended: !!pairing && pairing.view === 2
    readonly property bool scanned: pairing.scanned
    readonly property bool pinRequest: pairing.pinRequest
    readonly property bool showPin: pairing.pin.length > 0
    readonly property int pad: 24
    readonly property int qrSide: 288

    implicitWidth: ended ? 400 : pad * 3 + qrSide + 280
    implicitHeight: (ended ? done.implicitHeight : body.implicitHeight) + pad * 2
    radius: Math.round(14 * Theme.radiusScale)
    color: Theme.surface
    border.width: 1
    border.color: Theme.stroke
    Accessible.role: Accessible.Dialog
    Accessible.name: ended ? pairing.endedTitle : qsTr("Pair a new device")
    focus: true
    // Closing is the same answer as Deny.
    Keys.onEscapePressed: ended ? pairing.dismiss() : pairing.deny()

    function say(text) { if (text.length > 0) card.Accessible.announce(text) }
    onScannedChanged: if (scanned) say(pinRequest ? qsTr("PIN entered. Approve is now available.")
                                                 : qsTr("Scanned. Approve is now available."))
    onEndedChanged: if (ended) { say(pairing.endedText); Qt.callLater(doneButton.forceActiveFocus) }
    Connections {
        target: card.pairing
        function onChanged() { if (!card.ended) card.say(card.pairing.message) }
    }
    // The safe answer has the focus: a stray Return never pairs anything.
    Component.onCompleted: Qt.callLater(function () { (card.ended ? doneButton : denyButton).forceActiveFocus() })

    component Label: Text {
        textFormat: Text.PlainText
        color: Theme.textSecondary
        font.family: Theme.fontStack
        font.pixelSize: 12
        wrapMode: Text.WordWrap
    }
    component Value: Text {
        textFormat: Text.PlainText
        color: Theme.text
        font.family: Theme.fontStack
        font.pixelSize: 14
        wrapMode: Text.WrapAnywhere
    }

    Column {
        id: done
        visible: card.ended
        x: card.pad
        y: card.pad
        width: card.width - card.pad * 2
        spacing: 12
        Value {
            width: parent.width
            text: card.pairing.endedTitle
            font.pixelSize: 20
            font.weight: Font.DemiBold
            wrapMode: Text.WordWrap
        }
        Label { width: parent.width; text: card.pairing.endedText; font.pixelSize: 13 }
        Item {
            width: parent.width
            height: doneButton.height
            PairButton {
                id: doneButton
                objectName: "pairDone"
                anchors.right: parent.right
                text: qsTr("Done")
                onActivated: card.pairing.dismiss()
            }
        }
    }

    Column {
        id: body
        visible: !card.ended
        x: card.pad
        y: card.pad
        width: card.width - card.pad * 2
        spacing: 16

        Value {
            objectName: "pairTitle"
            text: qsTr("Pair a new device")
            font.pixelSize: 22
            font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        Row {
            spacing: card.pad

            Column {
                spacing: 12
                Item {
                    width: card.qrSide
                    // Nothing to scan any more: the room goes to what the device may do.
                    height: card.scanned || card.showPin ? 176 : card.qrSide

                    // The code, on its own light ground in every theme.
                    Rectangle {
                        anchors.fill: parent
                        visible: card.pairing.hasQr
                        radius: Math.round(10 * Theme.radiusScale)
                        color: "white"
                        QrView {
                            objectName: "pairQr"
                            anchors.fill: parent
                            anchors.margins: 6
                            source: card.pairing
                            Accessible.role: Accessible.Graphic
                            Accessible.name: qsTr("QR code for the new device. Scan it with the device.")
                        }
                    }
                    // What stands there instead: the scan, or why there is no code.
                    Rectangle {
                        anchors.fill: parent
                        visible: !card.pairing.hasQr
                        radius: Math.round(10 * Theme.radiusScale)
                        color: Theme.raised
                        border.width: 1
                        border.color: Theme.hairline
                        Column {
                            anchors.centerIn: parent
                            width: parent.width - 48
                            spacing: 12
                            Rectangle {
                                visible: card.scanned
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: 64
                                height: 64
                                radius: 32
                                color: "transparent"
                                border.width: 3
                                border.color: Theme.ok
                                Rectangle {   // a check mark out of two strokes
                                    x: 17; y: 33; width: 17; height: 4; radius: 2; rotation: 45; color: Theme.ok
                                }
                                Rectangle {
                                    x: 25; y: 29; width: 29; height: 4; radius: 2; rotation: -48; color: Theme.ok
                                }
                            }
                            Value {
                                objectName: "pairPin"
                                visible: card.showPin
                                width: parent.width
                                horizontalAlignment: Text.AlignHCenter
                                text: card.pairing.pin
                                font.pixelSize: 48
                                font.weight: Font.DemiBold
                                font.features: { "tnum": 1 }
                                wrapMode: Text.NoWrap
                                // Read out, so that a person who cannot see it can type it.
                                Accessible.role: Accessible.StaticText
                                Accessible.name: qsTr("PIN %1").arg(text.replace(/ /g, "").split("").join(" "))
                            }
                            Value {
                                visible: !card.showPin
                                objectName: "pairNoCode"
                                width: parent.width
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.WordWrap
                                text: !card.scanned ? card.pairing.unavailableReason
                                    : card.pinRequest ? qsTr("PIN entered. Allow %1?").arg(card.pairing.deviceName)
                                    : qsTr("Scanned")
                                font.pixelSize: card.scanned ? 18 : 14
                                font.weight: card.scanned ? Font.DemiBold : Font.Normal
                                Accessible.role: Accessible.StaticText
                                Accessible.name: text
                            }
                        }
                    }
                }
                Label {
                    objectName: "pairInstruction"
                    width: card.qrSide
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 13
                    wrapMode: Text.WordWrap
                    text: card.pinRequest && card.scanned ? qsTr("If you typed it, click Approve.")
                        : card.showPin ? qsTr("Type this PIN on %1").arg(card.pairing.deviceName)
                        : card.scanned ? qsTr("Check the code, then click Approve.")
                        : card.pairing.hasQr ? qsTr("Scan with the device, then click Approve.")
                        : card.pinRequest ? qsTr("Approve needs the PIN first.")
                        : qsTr("Approve needs a scan first.")
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }

            Column {
                width: 280
                spacing: 16

                Column {
                    width: parent.width
                    spacing: 4
                    Label { text: qsTr("Name given by the device") }
                    Value {
                        objectName: "pairName"
                        width: parent.width
                        text: card.pairing.deviceName
                        font.pixelSize: 16
                        font.weight: Font.DemiBold
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        Accessible.role: Accessible.StaticText
                        Accessible.name: qsTr("Name given by the device: %1").arg(text)
                    }
                }
                Row {
                    spacing: 16
                    Column {
                        width: 100
                        spacing: 4
                        Label { text: qsTr("Type") }
                        Value {
                            objectName: "pairPlatform"
                            text: card.pairing.platformLabel
                            Accessible.role: Accessible.StaticText
                            Accessible.name: qsTr("Type: %1").arg(text)
                        }
                    }
                    Column {
                        width: 164
                        spacing: 4
                        Label { text: qsTr("Address") }
                        Value {
                            objectName: "pairAddress"
                            width: parent.width
                            text: card.pairing.address
                            Accessible.role: Accessible.StaticText
                            Accessible.name: qsTr("Address: %1").arg(text)
                        }
                    }
                }
                // Not beside a PIN: two six-digit numbers would invite typing the wrong one.
                Column {
                    visible: !card.pinRequest
                    width: parent.width
                    spacing: 4
                    Label { text: qsTr("Code") }
                    Value {
                        objectName: "pairCode"
                        text: card.pairing.verifyCode
                        font.pixelSize: 32
                        font.weight: Font.DemiBold
                        font.features: { "tnum": 1 }
                        Accessible.role: Accessible.StaticText
                        Accessible.name: qsTr("Code %1").arg(text.split("").join(" "))
                    }
                    Label { width: parent.width; text: qsTr("The device shows the same code.") }
                }
            }
        }

        Column {
            objectName: "pairRights"
            visible: card.scanned
            width: parent.width
            spacing: 8
            Rectangle { width: parent.width; height: 1; color: Theme.hairline }
            Value {
                text: qsTr("What this device may do")
                font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Label {
                width: parent.width
                text: qsTr("If you approve, it can see your agents and answer questions. The rest is off unless you switch it on here.")
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            PairSwitch {
                objectName: "pairSessions"
                width: parent.width
                text: qsTr("See your coding sessions")
                on: card.pairing.shareSessions
                enabled: !card.pairing.busy
                onToggled: function (value) { card.pairing.shareSessions = value }
            }
            PairSwitch {
                objectName: "pairTasks"
                width: parent.width
                text: qsTr("See your tasks")
                on: card.pairing.shareTasks
                enabled: !card.pairing.busy
                onToggled: function (value) { card.pairing.shareTasks = value }
            }
        }

        Value {
            objectName: "pairMessage"
            visible: text.length > 0
            width: parent.width
            wrapMode: Text.WordWrap
            text: card.pairing.message
            color: Theme.warning
            font.pixelSize: 13
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }

        Item {
            width: parent.width
            height: denyButton.height
            Column {
                anchors.verticalCenter: parent.verticalCenter
                Label {
                    objectName: "pairState"
                    visible: card.pairing.hasQr || card.showPin
                    text: card.showPin ? qsTr("Waiting for the PIN") : qsTr("Waiting for the scan")
                    font.pixelSize: 13
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
                // The window does not take the keyboard by itself.
                Label {
                    objectName: "pairKeyHint"
                    visible: !card.Window.active
                    text: qsTr("Super+Alt+P to use the keyboard")
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }
            Row {
                anchors.right: parent.right
                spacing: 8
                PairButton {
                    id: denyButton
                    objectName: "pairDeny"
                    text: qsTr("Deny")
                    enabled: !card.pairing.busy
                    onActivated: card.pairing.deny()
                }
                PairButton {
                    objectName: "pairApprove"
                    text: qsTr("Approve")
                    primary: true
                    assistivePress: false
                    enabled: card.scanned && !card.pairing.busy
                    hint: card.scanned ? qsTr("Pair this device. Use the keyboard or the pointer.")
                                       : card.pinRequest ? qsTr("Available after the PIN has been typed on the device.")
                                       : qsTr("Available after the device has scanned the code.")
                    onActivated: card.pairing.approve()
                }
            }
        }
    }
}
