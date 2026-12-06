// SPDX-License-Identifier: AGPL-3.0-or-later
// taOS lock screen for KWin's screen locker (kscreenlocker_greet). Plain QtQuick only: no Plasma modules.
// The greeter provides `authenticator` (PAM). Colours follow the taOS graphite dark tokens (QML hex is #AARRGGBB).
import QtQuick
import QtQuick.Controls

Item {
    id: root
    readonly property color ink: "#EDEDEE"
    readonly property color inkDim: "#A3A3A8"
    readonly property color field: "#CC1A1A1C"
    readonly property color hairline: "#24FFFFFF"
    readonly property color danger: "#E0786F"
    property string message: ""
    property bool busy: false

    Rectangle { anchors.fill: parent; color: "#0B0B0C" }
    Image {
        anchors.fill: parent
        source: "file:///usr/share/taos/wallpapers/neural/dark-3840x1200.jpg"
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        opacity: 0.55
    }

    Column {
        id: clock
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.16
        spacing: 4
        Text {
            id: time
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.ink
            font.family: "Inter"; font.pixelSize: 96; font.weight: Font.Light
            text: Qt.formatTime(new Date(), "HH:mm")
        }
        Text {
            id: date
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.inkDim
            font.family: "Inter"; font.pixelSize: 20
            text: Qt.formatDate(new Date(), "dddd d MMMM")
        }
        Timer {
            interval: 1000; running: true; repeat: true
            onTriggered: { time.text = Qt.formatTime(new Date(), "HH:mm"); date.text = Qt.formatDate(new Date(), "dddd d MMMM"); }
        }
    }

    Column {
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.70
        spacing: 12
        width: 280

        TextField {
            id: password
            width: parent.width; height: 40
            echoMode: TextInput.Password
            placeholderText: "Password"
            placeholderTextColor: root.inkDim
            color: root.ink
            font.family: "Inter"; font.pixelSize: 14
            horizontalAlignment: TextInput.AlignHCenter
            enabled: !root.busy
            focus: true
            background: Rectangle { radius: 20; color: root.field; border.width: 1; border.color: password.activeFocus ? "#4DFFFFFF" : root.hairline }
            Keys.onEscapePressed: text = ""
            onAccepted: {
                if (text.length === 0) return;
                root.busy = true; root.message = "";
                authenticator.respond(text);
            }
        }
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            color: root.message.length ? root.danger : root.inkDim
            font.family: "Inter"; font.pixelSize: 13
            text: root.message.length ? root.message : "Enter your password to unlock"
            wrapMode: Text.WordWrap
        }
    }

    Connections {
        target: authenticator
        function onFailed(kind) {
            root.busy = false; password.text = ""; password.forceActiveFocus();
            root.message = "Wrong password. Try again.";
            authenticator.startAuthenticating();
        }
        function onSucceeded() { Qt.quit(); }
        function onInfoMessageChanged() { if (authenticator.infoMessage) root.message = authenticator.infoMessage; }
        function onErrorMessageChanged() { if (authenticator.errorMessage) root.message = authenticator.errorMessage; }
    }
    Component.onCompleted: { authenticator.startAuthenticating(); password.forceActiveFocus(); }
}
