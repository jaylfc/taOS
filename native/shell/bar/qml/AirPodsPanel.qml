// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The AirPods part of a device row in the sound menu, shown under the AirPods' own row while they are
// connected: battery of each pod and the case, noise control, conversation awareness, pause when a pod
// comes out, and the name. A face over the AirPods engine (taos-airpods); nothing is kept here.
Item {
    id: panel
    readonly property string fontFamily: Theme.fontStack
    readonly property bool ready: AirPods.phase === "ready" || AirPods.phase === "starting"
    readonly property var modes: AirPods.modes
    property bool renaming: false

    width: parent ? parent.width : 332
    height: col.implicitHeight + 8
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("%1 settings").arg(AirPods.name)

    Column {
        id: col
        x: 10; y: 2
        width: parent.width - 20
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
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: Theme.textSecondary
                font.family: panel.fontFamily; font.pixelSize: 12; font.weight: Font.Medium
            }
            PillButton {
                id: renameBtn
                objectName: "airpodsRename"
                visible: panel.ready
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Rename")
                accessibleName: qsTr("Rename %1").arg(AirPods.name)
                onActivated: panel.renaming = true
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
        // ---- the AirPods link gave up: say so, and offer to try again ----
        Column {
            visible: AirPods.phase === "failed"
            width: parent.width
            spacing: 8
            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                text: qsTr("Sound still works. Battery and noise control need the AirPods close by and awake.")
                color: Theme.textSecondary
                font.family: panel.fontFamily; font.pixelSize: 12
            }
            PillButton {
                objectName: "airpodsRetry"
                text: qsTr("Try again")
                onActivated: AirPods.retry()
            }
        }

        // ---- battery ----
        Row {
            visible: panel.ready
            width: parent.width
            BudBattery { objectName: "airpodsLeft"; visible: !AirPods.headset; width: parent.width / 3; label: qsTr("Left"); level: AirPods.left; charging: AirPods.leftCharging }
            BudBattery { objectName: "airpodsRight"; visible: !AirPods.headset; width: parent.width / 3; label: qsTr("Right"); level: AirPods.right; charging: AirPods.rightCharging }
            BudBattery { objectName: "airpodsCase"; visible: !AirPods.headset; width: parent.width / 3; label: qsTr("Case"); level: AirPods.caseLevel; charging: AirPods.caseCharging }
            BudBattery { objectName: "airpodsHeadset"; visible: AirPods.headset; width: parent.width; label: qsTr("Battery"); level: AirPods.headsetLevel; charging: AirPods.headsetCharging }
        }

        // ---- noise control ----
        MenuSegmented {
            visible: panel.ready && panel.modes.length > 0
            width: parent.width
            label: qsTr("Noise control")
            namePrefix: "mode_"
            // Short names fit four across on one line; the full name is spoken and shown on hover.
            options: panel.modes.map(function (m) {
                return { value: m, label: m === "anc" ? qsTr("Noise") : AirPods.modeLabel(m), name: AirPods.modeLabel(m) }
            })
            current: AirPods.mode
            pending: AirPods.pendingMode
            onPicked: function (v) { if (v !== AirPods.mode && v !== AirPods.pendingMode) AirPods.setMode(v) }
        }

        // ---- switches ----
        SwitchRow {
            visible: panel.ready && AirPods.conversationSupported
            width: parent.width
            switchName: "airpodsConversation"
            title: qsTr("Conversation awareness")
            note: qsTr("Lowers media and lets voices in when you speak")
            checked: AirPods.conversation
            onToggled: function (on) { AirPods.setConversation(on) }
        }
        SwitchRow {
            visible: panel.ready
            width: parent.width
            switchName: "airpodsAutoPause"
            title: qsTr("Pause when taken out")
            note: qsTr("While the AirPods play the sound, taking one out pauses it")
            checked: AirPods.autoPause
            onToggled: function (on) { AirPods.setAutoPause(on) }
        }

        // ---- a change that did not work, in plain words ----
        ErrorNote {
            width: parent.width
            text: AirPods.errorText
            onDismissed: AirPods.clearError()
        }
    }
}
