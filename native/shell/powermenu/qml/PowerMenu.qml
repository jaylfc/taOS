// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.PowerMenu

// Restart, Power off, Cancel in the middle of the screen. A tap beside the card or Escape closes it.
Item {
    id: root
    focus: true
    Keys.onEscapePressed: Power.close()
    Keys.onDownPressed: nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
    Keys.onUpPressed: nextItemInFocusChain(false).forceActiveFocus(Qt.BacktabFocusReason)

    Rectangle { anchors.fill: parent; color: Style.scrim }
    MouseArea { objectName: "outside"; anchors.fill: parent; onClicked: Power.close(); Accessible.ignored: true }

    Rectangle {
        id: card
        objectName: "card"
        anchors.centerIn: parent
        width: Math.min(Style.space(320), root.width - Style.space(32))
        height: rows.implicitHeight + Style.space(32)
        radius: Style.radius(22)
        color: Style.ground
        border.width: Math.max(1, Style.borderWidth)
        border.color: Style.glassStroke
        Accessible.role: Accessible.Dialog
        Accessible.name: qsTr("Power")
        MouseArea { anchors.fill: parent; Accessible.ignored: true }   // a tap between the rows is not a tap outside

        Column {
            id: rows
            x: Style.space(16)
            y: Style.space(16)
            width: parent.width - 2 * x
            spacing: Style.space(10)
            MenuButton {
                objectName: "reboot"
                width: parent.width
                kind: "reboot"
                asking: Power.armed === kind
                label: Power.running === kind ? qsTr("Restarting...") : asking ? qsTr("Tap again to restart") : qsTr("Restart")
                onActivated: Power.tap(kind)
            }
            MenuButton {
                objectName: "poweroff"
                width: parent.width
                kind: "poweroff"
                asking: Power.armed === kind
                label: Power.running === kind ? qsTr("Powering off...") : asking ? qsTr("Tap again to power off") : qsTr("Power off")
                onActivated: Power.tap(kind)
            }
            Text {
                objectName: "failed"
                visible: Power.failed.length > 0
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: Power.failed === "reboot" ? qsTr("The restart did not start.") : qsTr("Power off did not start.")
                color: Style.danger
                font.family: Style.fontStack
                font.pixelSize: Style.fontSize
                Accessible.role: Accessible.AlertMessage
                Accessible.name: text
            }
            MenuButton {
                objectName: "cancel"
                width: parent.width
                label: qsTr("Cancel")
                onActivated: Power.close()
            }
        }
    }
}
