// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.QuickSettings
import "qrc:/taos/bar/qml" as BarQml

// The bottom line: who is signed in, Settings, Lock and the power choices. Restart and Shut down ask with a
// second press, as at the login screen.
Column {
    id: foot
    spacing: 9
    property bool open: false      // the power choices are showing
    property string armed: ""      // "reboot" or "poweroff" waiting for its second press

    readonly property bool locked: Session.locked   // nothing to change or power off at the lock screen
    onOpenChanged: armed = ""
    onLockedChanged: if (locked) open = false
    function run(program, args) { Host.closeMenu(); Host.runCommand(program, args) }
    function power(verb) {
        if (verb !== "suspend" && foot.armed !== verb) { foot.armed = verb; disarm.restart(); return }
        run("systemctl", [verb])
    }
    Timer { id: disarm; interval: 5000; onTriggered: foot.armed = "" }

    Item {
        width: parent.width
        height: 30

        Rectangle {
            id: avatar
            x: 6
            anchors.verticalCenter: parent.verticalCenter
            visible: Session.userName.length > 0
            width: 30; height: 30; radius: 15
            color: Theme.accent
            Text {
                anchors.centerIn: parent
                visible: Session.userPicture.toString() === ""
                text: Session.userName.charAt(0).toUpperCase()
                textFormat: Text.PlainText
                color: Theme.accentText
                font.family: Theme.fontStack; font.pixelSize: Theme.fontSize + 1; font.weight: Font.DemiBold
                Accessible.ignored: true
            }
            // A canvas clips to a circle in every renderer.
            Canvas {
                id: face
                objectName: "foot-face"
                anchors.fill: parent
                readonly property string source: Session.userPicture.toString()
                visible: source !== ""
                onSourceChanged: if (source !== "") loadImage(source)
                Component.onCompleted: if (source !== "") loadImage(source)
                onImageLoaded: requestPaint()
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.reset()
                    if (source === "" || !isImageLoaded(source)) return
                    ctx.beginPath()
                    ctx.arc(width / 2, height / 2, width / 2, 0, Math.PI * 2)
                    ctx.clip()
                    ctx.drawImage(source, 0, 0, width, height)
                }
            }
        }
        Text {
            objectName: "foot-name"
            anchors.left: avatar.right; anchors.leftMargin: 12
            anchors.right: keys.left; anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            visible: text.length > 0
            text: Session.userName
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: Theme.text
            font.family: Theme.fontStack; font.pixelSize: Theme.fontSize + 1; font.weight: Font.Bold
        }
        Row {
            id: keys
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter

            FootKey {
                objectName: "foot-settings"
                visible: Session.hasSettings && !foot.locked
                glyph: "cog"; label: qsTr("Settings")
                onClicked: foot.run("taos-settings", [])
            }
            FootKey {
                objectName: "foot-lock"
                glyph: "lock"; label: qsTr("Lock")
                onClicked: foot.run("loginctl", ["lock-session"])
            }
            FootKey {
                objectName: "foot-power"
                visible: !foot.locked
                glyph: "pow"; label: qsTr("Power menu")
                lit: foot.open
                onClicked: foot.open = !foot.open
            }
        }
    }

    Row {
        visible: foot.open
        anchors.right: parent.right
        spacing: 8
        BarQml.PillButton { objectName: "power-suspend"; text: qsTr("Sleep"); onActivated: foot.power("suspend") }
        BarQml.PillButton {
            objectName: "power-reboot"
            text: foot.armed === "reboot" ? qsTr("Restart?") : qsTr("Restart")
            onActivated: foot.power("reboot")
        }
        BarQml.PillButton {
            objectName: "power-poweroff"
            text: foot.armed === "poweroff" ? qsTr("Shut down?") : qsTr("Shut down")
            onActivated: foot.power("poweroff")
        }
    }

    component FootKey: Item {
        id: key
        property string glyph: ""
        property string label: ""
        property bool lit: false
        signal clicked()
        width: 30; height: 30
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: label
        Accessible.focusable: true
        Accessible.onPressAction: key.clicked()
        Keys.onReturnPressed: key.clicked()
        Keys.onEnterPressed: key.clicked()
        Keys.onSpacePressed: key.clicked()
        Rectangle {
            anchors.fill: parent; radius: 15
            color: keyArea.pressed ? Theme.pressed : key.lit || keyArea.containsMouse ? Theme.hover : "transparent"
            border.width: key.activeFocus ? 2 : 0
            border.color: Theme.focusRing
        }
        QsGlyph { anchors.centerIn: parent; name: key.glyph }
        MouseArea { id: keyArea; anchors.fill: parent; hoverEnabled: true; onClicked: key.clicked() }
    }
}
