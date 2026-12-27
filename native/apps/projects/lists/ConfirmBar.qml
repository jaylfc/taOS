// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// A question before something is deleted: the words, Cancel and the action.
Rectangle {
    id: root
    property string message: ""
    property string messageName: ""
    property string cancelName: ""
    property string confirmName: ""
    property string confirmText: qsTr("Delete")
    property bool narrow: false
    signal cancelled()
    signal confirmed()

    function focusCancel() { cancelButton.forceActiveFocus() }

    implicitHeight: barCol.implicitHeight + 2 * Look.space3
    radius: Look.radiusControl
    color: Look.tint(Look.danger, 0.08)
    border.width: 1
    border.color: Look.tint(Look.danger, 0.35)

    ColumnLayout {
        id: barCol
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.margins: Look.space3
        spacing: Look.space2
        TaosText {
            objectName: root.messageName
            Layout.fillWidth: true
            text: root.message
            wrapMode: Text.Wrap
            color: Look.text
            font.pixelSize: Look.body
            Accessible.role: Accessible.AlertMessage
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            Item { Layout.fillWidth: true }
            TaosButton {
                id: cancelButton
                objectName: root.cancelName
                text: qsTr("Cancel")
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                onClicked: root.cancelled()
            }
            TaosButton {
                objectName: root.confirmName
                text: root.confirmText
                variant: "danger"
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                onClicked: root.confirmed()
            }
        }
    }
}
