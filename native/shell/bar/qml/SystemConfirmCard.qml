// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// "Restart this computer now?" with its two buttons. It waits as long as the person does.
Rectangle {
    objectName: "confirmCard"
    visible: SystemMenu.armedAction !== ""
    width: parent ? parent.width : 260
    height: confirmCol.implicitHeight + 16
    radius: 10
    color: Theme.hover
    border.width: 1
    border.color: Theme.stroke
    Accessible.role: Accessible.Pane
    Accessible.name: question.text

    function focusCancel() {
        if (visible) no.forceActiveFocus(Qt.TabFocusReason)
    }

    Column {
        id: confirmCol
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 }
        spacing: 8
        Text {
            id: question
            width: parent.width
            wrapMode: Text.WordWrap
            text: SystemMenu.armedAction === "restart" ? qsTr("Restart this computer now?")
                : SystemMenu.armedAction === "shutdown" ? qsTr("Shut down this computer now?")
                : qsTr("Sign out of this session now?")
            color: Theme.text
            font.family: Theme.fontStack
            font.pixelSize: 12
            font.weight: Font.Medium
            renderType: Text.NativeRendering
        }
        Row {
            spacing: 8
            PillButton {
                objectName: "confirmYes"
                text: SystemMenu.armedAction === "restart" ? qsTr("Restart")
                    : SystemMenu.armedAction === "shutdown" ? qsTr("Shut down")
                    : qsTr("Sign out")
                onActivated: SystemMenu.confirmAction(SystemMenu.armedAction)
            }
            PillButton {
                id: no
                objectName: "confirmNo"
                text: qsTr("Cancel")
                onActivated: SystemMenu.cancelConfirm()
            }
        }
    }
}
