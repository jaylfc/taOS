// SPDX-License-Identifier: AGPL-3.0-or-later
// The PIN sheet: digits, delete, cancel, and an Unlock button for when the PIN is not checked by itself. It only collects digits and reports them;
// it never decides anything. The caller hands the digits to the greeter's authenticator.
import QtQuick
import "icons.js" as Icons

Item {
    id: pad
    property real u: 1
    property string pin: ""
    property string message: ""
    property bool busy: false
    property bool waiting: false      // the delay after a wrong PIN: digits can be typed, Unlock waits
    property bool buttonShown: true
    readonly property int maxDigits: 32
    signal submitted(string pin)
    signal cancelled()

    readonly property color ink: "#EDEDEE"
    readonly property color inkDim: "#A3A3A8"
    readonly property color danger: "#E0786F"

    function clear() { pin = "" }
    function shake() { shakeAnim.restart() }
    function press(d) { if (!busy && pin.length < maxDigits) pin = pin + d }
    function erase() { if (!busy && pin.length > 0) pin = pin.slice(0, -1) }
    function submit() { if (!busy && !waiting && pin.length > 0) pad.submitted(pin) }

    // The sheet itself. It swallows touches so nothing underneath can be reached while it is open.
    MouseArea { anchors.fill: parent }

    Rectangle {
        id: sheet
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        width: parent.width
        height: 520 * pad.u
        radius: 28 * pad.u
        color: "#1C1C20"
        border.width: 1
        border.color: "#24FFFFFF"

        Rectangle {
            anchors.top: parent.top; anchors.topMargin: 10 * pad.u
            anchors.horizontalCenter: parent.horizontalCenter
            width: 44 * pad.u; height: 4 * pad.u; radius: height / 2; color: "#55FFFFFF"
        }

        Column {
            id: body
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top; anchors.topMargin: 30 * pad.u
            spacing: 12 * pad.u
            transform: Translate { id: shakeShift }

            Text {
                objectName: "pin-message"
                anchors.horizontalCenter: parent.horizontalCenter
                color: pad.message.length ? pad.danger : pad.inkDim
                font.pixelSize: 14 * pad.u
                textFormat: Text.PlainText        // PAM can put its own text here
                text: pad.message.length ? pad.message : "Enter your PIN"
            }
            Row {
                id: dots
                objectName: "pin-dots"
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 10 * pad.u
                height: 14 * pad.u
                Repeater {
                    model: pad.pin.length
                    Rectangle { width: 11 * pad.u; height: width; radius: width / 2; color: pad.ink; anchors.verticalCenter: parent.verticalCenter }
                }
            }
            Grid {
                anchors.horizontalCenter: parent.horizontalCenter
                columns: 3
                spacing: 14 * pad.u
                Repeater {
                    model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "cancel", "0", "delete"]
                    Rectangle {
                        id: key
                        readonly property bool isDigit: modelData.length === 1
                        objectName: "key-" + modelData
                        width: 66 * pad.u; height: width; radius: width / 2
                        color: isDigit ? (hit.pressed ? "#33FFFFFF" : "#12FFFFFF") : (hit.pressed ? "#1FFFFFFF" : "transparent")
                        border.width: isDigit ? 1 : 0
                        border.color: "#1AFFFFFF"
                        Text {
                            visible: key.isDigit
                            anchors.centerIn: parent
                            text: modelData
                            color: pad.ink
                            font.pixelSize: 28 * pad.u; font.weight: Font.Light
                        }
                        Text {
                            visible: modelData === "cancel"
                            anchors.centerIn: parent
                            text: "Cancel"
                            color: pad.ink
                            font.pixelSize: 15 * pad.u
                        }
                        Glyph {
                            visible: modelData === "delete"
                            anchors.centerIn: parent
                            paths: Icons.back; size: 26 * pad.u; color: pad.ink
                        }
                        MouseArea {
                            id: hit
                            anchors.fill: parent
                            onClicked: {
                                if (modelData === "cancel") pad.cancelled()
                                else if (modelData === "delete") pad.erase()
                                else pad.press(modelData)
                            }
                        }
                    }
                }
            }
            Rectangle {
                objectName: "key-submit"
                // Its place stays when it is away, so that no key moves under a finger.
                opacity: pad.buttonShown ? 1 : 0
                enabled: pad.buttonShown
                anchors.horizontalCenter: parent.horizontalCenter
                width: 3 * 66 * pad.u + 2 * 14 * pad.u; height: 48 * pad.u; radius: height / 2
                readonly property bool ready: pad.pin.length > 0 && !pad.busy && !pad.waiting
                color: ready ? "#EDEDEE" : "#26FFFFFF"
                Text {
                    anchors.centerIn: parent
                    text: "Unlock"
                    color: parent.ready ? "#111113" : pad.inkDim
                    font.pixelSize: 16 * pad.u; font.weight: Font.Medium
                }
                MouseArea { anchors.fill: parent; onClicked: pad.submit() }
            }
        }
    }

    SequentialAnimation {
        id: shakeAnim
        NumberAnimation { target: shakeShift; property: "x"; to: -14 * pad.u; duration: 60 }
        NumberAnimation { target: shakeShift; property: "x"; to: 14 * pad.u; duration: 90 }
        NumberAnimation { target: shakeShift; property: "x"; to: -8 * pad.u; duration: 80 }
        NumberAnimation { target: shakeShift; property: "x"; to: 0; duration: 60 }
    }
}
