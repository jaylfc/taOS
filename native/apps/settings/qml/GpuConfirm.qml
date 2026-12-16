// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Style 1.0

// Asked before a change is applied: what it does, and what happens to things already running. Nothing is applied
// or restarted until the person presses Apply.
Rectangle {
    id: sheet
    property string effect: ""
    property string note: ""
    signal confirmed()
    signal cancelled()
    objectName: "gpuConfirm"
    color: TaosStyle.scrim
    visible: false
    Accessible.role: Accessible.Dialog
    Accessible.name: qsTr("Apply this change?")
    function open() { visible = true; cancelBtn.forceActiveFocus() }
    function close() { visible = false }
    Keys.onEscapePressed: { close(); cancelled() }
    MouseArea { anchors.fill: parent }   // the page underneath does not take clicks while this asks

    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width - 32, 440)
        height: box.implicitHeight + 40
        radius: TaosStyle.radius
        color: TaosStyle.raised
        border.width: 1
        border.color: TaosStyle.hairline
        ColumnLayout {
            id: box
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 20 }
            spacing: 12
            Txt {
                Layout.fillWidth: true
                text: qsTr("Apply this change?")
                font.pixelSize: TaosStyle.titleSize
                font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
            }
            Txt { Layout.fillWidth: true; text: sheet.effect }
            Txt { Layout.fillWidth: true; text: sheet.note; color: TaosStyle.textSecondary; font.pixelSize: TaosStyle.smallSize }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 4
                spacing: 8
                Item { Layout.fillWidth: true }
                Btn { id: cancelBtn; text: qsTr("Cancel"); onClicked: { sheet.close(); sheet.cancelled() } }
                Btn { objectName: "gpuConfirmApply"; kind: "accent"; text: qsTr("Apply"); onClicked: { sheet.close(); sheet.confirmed() } }
            }
        }
    }
}
