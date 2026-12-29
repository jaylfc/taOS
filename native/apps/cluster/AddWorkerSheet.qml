// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Sheet to pair a computer manually via POST /api/cluster/pairing/manual.
C.Popup {
    id: root
    objectName: "addWorkerSheet"
    required property var machines
    readonly property bool compactLayout: parent ? Look.isCompact(parent.width) : false

    parent: C.Overlay.overlay
    modal: true
    dim: true
    focus: true
    padding: 0
    closePolicy: C.Popup.NoAutoClose
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: null

    function ask() {
        machines.clearAddMessages()
        urlField.text = ""
        codeField.text = ""
        open()
    }
    function dismiss() {
        if (!machines.adding)
            close()
    }
    function submit() {
        if (machines.adding)
            return
        machines.addWorker(urlField.text, codeField.text)
    }

    onOpened: urlField.forceActiveFocus(Qt.TabFocusReason)
    onClosed: {
        urlField.clear()
        codeField.clear()
        machines.clearAddMessages()
    }

    Connections {
        target: root.machines
        function onWorkerAdded() {
            root.close()
        }
    }

    contentItem: FocusScope {
        Accessible.role: Accessible.Dialog
        Accessible.name: qsTr("Add a computer")
        Keys.onEscapePressed: root.dismiss()
        MouseArea {
            anchors.fill: parent
            onClicked: (mouse) => {
                if (!box.contains(mapToItem(box, mouse.x, mouse.y)))
                    root.dismiss()
            }
        }
        Rectangle {
            id: box
            width: root.compactLayout ? parent.width : Math.min(480, parent.width - 2 * Look.space5)
            height: Math.min(column.implicitHeight + 2 * pad, parent.height - 2 * Look.space4)
            readonly property int pad: root.compactLayout ? Look.space4 : Look.space5
            x: Math.round((parent.width - width) / 2)
            y: root.compactLayout ? parent.height - height : Math.round((parent.height - height) / 2)
            radius: Look.radiusAsk
            color: Look.surface
            border.width: 1
            border.color: Look.hairline
            Flickable {
                anchors.fill: parent
                anchors.margins: parent.pad
                contentHeight: column.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ColumnLayout {
                    id: column
                    width: parent.width
                    spacing: Look.space4

                    TaosText {
                        Layout.fillWidth: true
                        text: qsTr("Add a computer")
                        font.pixelSize: Look.heading
                        font.weight: Font.Bold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: qsTr("Enter the address and pairing code shown on the computer you want to join to this cluster.")
                        wrapMode: Text.Wrap
                        font.pixelSize: Look.body
                        color: Look.textSecondary
                    }
                    FormField {
                        Layout.fillWidth: true
                        label: qsTr("Computer address")
                        help: qsTr("For example, http://192.168.1.40:8080")
                        TaosField {
                            id: urlField
                            objectName: "addWorkerUrl"
                            Layout.fillWidth: true
                            implicitHeight: Look.minHit
                            accessibleName: qsTr("Computer address")
                            enabled: !root.machines.adding
                            inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase
                            onAccepted: codeField.forceActiveFocus(Qt.TabFocusReason)
                        }
                    }
                    FormField {
                        Layout.fillWidth: true
                        label: qsTr("Pairing code")
                        TaosField {
                            id: codeField
                            objectName: "addWorkerCode"
                            Layout.fillWidth: true
                            implicitHeight: Look.minHit
                            accessibleName: qsTr("Pairing code")
                            enabled: !root.machines.adding
                            inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                            onAccepted: root.submit()
                        }
                    }
                    StatusBanner {
                        objectName: "addWorkerError"
                        Layout.fillWidth: true
                        text: root.machines.addError
                        tone: "danger"
                        glyph: "alert"
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        Item { Layout.fillWidth: true }
                        PillButton {
                            objectName: "addWorkerCancel"
                            big: true
                            text: qsTr("Cancel")
                            enabled: !root.machines.adding
                            onClicked: root.dismiss()
                        }
                        PillButton {
                            objectName: "addWorkerSubmit"
                            big: true
                            variant: "primary"
                            text: root.machines.adding ? qsTr("Adding...") : qsTr("Add computer")
                            enabled: !root.machines.adding && urlField.text.trim() !== "" && codeField.text.trim() !== ""
                            onClicked: root.submit()
                        }
                    }
                }
            }
        }
    }
}
