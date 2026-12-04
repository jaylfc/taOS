// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The AirPods part of the sound menu, shown while a pair is connected: battery of each pod and the
// case, noise control, conversation awareness, pause when a pod comes out, and the name. A face
// over the AirPods engine (taos-airpods); nothing is kept here.
Rectangle {
    id: panel
    readonly property string fontFamily: Theme.fontStack
    readonly property bool ready: AirPods.phase === "ready" || AirPods.phase === "starting"
    readonly property var modes: AirPods.modes
    property bool renaming: false

    width: parent ? parent.width : 332
    height: col.implicitHeight + 24
    radius: 10
    color: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, 0.05)
    border.width: 1
    border.color: Theme.stroke
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("%1 settings").arg(AirPods.name)

    function chosen(m) { return AirPods.pendingMode.length > 0 ? AirPods.pendingMode === m : AirPods.mode === m }

    Column {
        id: col
        x: 12; y: 12
        width: parent.width - 24
        spacing: 10

        // ---- model and rename (the name itself is the device row just above) ----
        Item {
            width: parent.width
            height: 24
            visible: !panel.renaming
            Text {
                anchors.left: parent.left
                anchors.right: renameBtn.left; anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                text: AirPods.phase === "failed" ? qsTr("%1, settings not reachable").arg(AirPods.modelName)
                      : panel.ready ? AirPods.modelName : qsTr("%1, connecting…").arg(AirPods.modelName)
                elide: Text.ElideRight
                color: Theme.textSecondary
                font.family: panel.fontFamily; font.pixelSize: 12; font.weight: Font.Medium
            }
            Rectangle {
                id: renameBtn
                objectName: "airpodsRename"
                visible: panel.ready
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: renameLabel.implicitWidth + 18; height: 24; radius: 12
                color: renameTap.pressed ? Theme.pressed : renameTap.containsMouse || activeFocus ? Theme.hover : "transparent"
                border.width: 1; border.color: Theme.stroke
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Rename %1").arg(AirPods.name)
                Accessible.onPressAction: panel.renaming = true
                Keys.onReturnPressed: panel.renaming = true
                Keys.onSpacePressed: panel.renaming = true
                Text { id: renameLabel; anchors.centerIn: parent; text: qsTr("Rename"); color: Theme.text; font.family: panel.fontFamily; font.pixelSize: 11; font.weight: Font.Medium }
                MouseArea { id: renameTap; anchors.fill: parent; hoverEnabled: true; onClicked: panel.renaming = true }
            }
        }
        PillField {
            id: nameField
            objectName: "airpodsNameField"
            visible: panel.renaming
            width: parent.width
            placeholder: qsTr("Name")
            actionName: qsTr("Rename")
            onVisibleChanged: if (visible) { text = AirPods.name; Qt.callLater(function () { nameField.forceActiveFocus() }) }
            onSubmitted: function (t) { if (t.trim().length > 0 && t.trim() !== AirPods.name) AirPods.rename(t); panel.renaming = false }
            onEscaped: panel.renaming = false
        }

        // ---- still connecting: the shape of what is coming ----
        Row {
            visible: !panel.ready && AirPods.phase !== "failed"
            spacing: 8
            Spinner { running: parent.visible; anchors.verticalCenter: parent.verticalCenter }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Reading battery and settings…")
                color: Theme.textSecondary
                font.family: panel.fontFamily; font.pixelSize: 12
            }
        }
        Text {
            visible: AirPods.phase === "failed"
            width: parent.width
            wrapMode: Text.WordWrap
            text: qsTr("Sound still works. Battery and noise control need the AirPods close by and awake: disconnect and connect them to try again.")
            color: Theme.textSecondary
            font.family: panel.fontFamily; font.pixelSize: 12
        }

        // ---- battery ----
        Row {
            visible: panel.ready
            width: parent.width
            BudBattery {
                objectName: "airpodsLeft"
                visible: !AirPods.headset
                width: parent.width / 3
                label: qsTr("Left")
                level: AirPods.left; charging: AirPods.leftCharging
            }
            BudBattery {
                objectName: "airpodsRight"
                visible: !AirPods.headset
                width: parent.width / 3
                label: qsTr("Right")
                level: AirPods.right; charging: AirPods.rightCharging
            }
            BudBattery {
                objectName: "airpodsCase"
                visible: !AirPods.headset
                width: parent.width / 3
                label: qsTr("Case")
                level: AirPods.caseLevel; charging: AirPods.caseCharging
            }
            BudBattery {
                objectName: "airpodsHeadset"
                visible: AirPods.headset
                width: parent.width
                label: qsTr("Battery")
                level: AirPods.headsetLevel; charging: AirPods.headsetCharging
            }
        }

        // ---- noise control ----
        Text {
            visible: panel.ready && panel.modes.length > 0
            text: qsTr("Noise control")
            color: Theme.textSecondary
            font.family: panel.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        Grid {
            id: modeGrid
            visible: panel.ready && panel.modes.length > 0
            width: parent.width
            columns: 2
            rowSpacing: 6
            columnSpacing: 6
            Accessible.role: Accessible.Grouping
            Accessible.name: qsTr("Noise control")
            Repeater {
                model: panel.modes
                delegate: ChoiceChip {
                    required property string modelData
                    required property int index
                    objectName: "mode_" + modelData
                    // An odd last choice takes the whole row.
                    width: (index === panel.modes.length - 1 && panel.modes.length % 2 === 1) ? modeGrid.width : (modeGrid.width - 6) / 2
                    height: 30
                    text: AirPods.modeLabel(modelData)
                    checked: panel.chosen(modelData)
                    accessibleName: AirPods.pendingMode === modelData ? qsTr("%1, changing").arg(text) : text
                    onActivated: if (!panel.chosen(modelData)) AirPods.setMode(modelData)
                }
            }
        }

        // ---- switches ----
        Item {
            visible: panel.ready && AirPods.conversationSupported
            width: parent.width
            height: visible ? 40 : 0
            Column {
                anchors.left: parent.left; anchors.right: caSwitch.left; anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1
                Text { width: parent.width; text: qsTr("Conversation awareness"); elide: Text.ElideRight; color: Theme.text; font.family: panel.fontFamily; font.pixelSize: 13; font.weight: Font.Medium }
                Text { width: parent.width; text: qsTr("Lowers media and lets voices in when you speak"); wrapMode: Text.WordWrap; color: Theme.textSecondary; font.family: panel.fontFamily; font.pixelSize: 11 }
            }
            MenuSwitch {
                id: caSwitch
                objectName: "airpodsConversation"
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                label: qsTr("Conversation awareness")
                checked: AirPods.conversation
                onToggled: function (on) { AirPods.setConversation(on) }
            }
        }
        Item {
            visible: panel.ready
            width: parent.width
            height: visible ? 40 : 0
            Column {
                anchors.left: parent.left; anchors.right: apSwitch.left; anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1
                Text { width: parent.width; text: qsTr("Pause when taken out"); elide: Text.ElideRight; color: Theme.text; font.family: panel.fontFamily; font.pixelSize: 13; font.weight: Font.Medium }
                Text { width: parent.width; text: qsTr("Media pauses when a pod leaves your ear"); wrapMode: Text.WordWrap; color: Theme.textSecondary; font.family: panel.fontFamily; font.pixelSize: 11 }
            }
            MenuSwitch {
                id: apSwitch
                objectName: "airpodsAutoPause"
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                label: qsTr("Pause when taken out")
                checked: AirPods.autoPause
                onToggled: function (on) { AirPods.setAutoPause(on) }
            }
        }

        // ---- a change that did not work, in plain words ----
        Rectangle {
            visible: AirPods.errorText.length > 0
            width: parent.width
            height: visible ? apErr.implicitHeight + 16 : 0
            radius: 8
            color: Qt.rgba(Theme.danger.r, Theme.danger.g, Theme.danger.b, 0.14)
            Accessible.role: Accessible.AlertMessage
            Accessible.name: AirPods.errorText
            Text { id: apErr; anchors.fill: parent; anchors.margins: 8; wrapMode: Text.WordWrap; text: AirPods.errorText; color: Theme.text; font.family: panel.fontFamily; font.pixelSize: 12 }
            MouseArea { anchors.fill: parent; onClicked: AirPods.clearError() }
        }
    }
}
