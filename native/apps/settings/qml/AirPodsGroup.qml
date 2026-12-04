// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// Settings > Network and Bluetooth > AirPods, shown while a pair is connected: the same engine and
// the same choices as the sound menu in the bar (battery, noise control, conversation awareness,
// pause when taken out, name), laid out as Settings rows. Below 520 px the rows stack.
Group {
    id: g
    readonly property var ap: Settings.airpods
    readonly property bool ready: ap.phase === "ready" || ap.phase === "starting"
    readonly property bool narrow: width < 520
    objectName: "settingsAirPods"
    heading: qsTr("AirPods")
    visible: ap.present

    SRow {
        settingId: "network.airpods"
        title: g.ap.name
        note: g.ap.phase === "failed" ? qsTr("%1. Settings not reachable: bring the AirPods close and reconnect them.").arg(g.ap.modelName)
              : g.ready ? g.ap.modelName : qsTr("%1. Connecting…").arg(g.ap.modelName)
    }
    // Battery: left, right and case (or the one battery of AirPods Max).
    Item {
        visible: g.ready
        width: parent.width
        height: visible ? 72 : 0
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 } height: 1; color: TaosStyle.hairline }
        Row {
            id: cells
            anchors { fill: parent; leftMargin: 16; rightMargin: 16 }
            Repeater {
                model: g.ap.headset ? [{ label: qsTr("Battery"), level: g.ap.headsetLevel, charging: g.ap.headsetCharging }]
                                    : [{ label: qsTr("Left"), level: g.ap.left, charging: g.ap.leftCharging },
                                       { label: qsTr("Right"), level: g.ap.right, charging: g.ap.rightCharging },
                                       { label: qsTr("Case"), level: g.ap.caseLevel, charging: g.ap.caseCharging }]
                delegate: Column {
                    required property var modelData
                    width: cells.width / (g.ap.headset ? 1 : 3)
                    y: 14
                    spacing: 2
                    Accessible.role: Accessible.StaticText
                    Accessible.name: qsTr("%1 battery, %2").arg(modelData.label).arg(g.ap.batteryWords(modelData.level, modelData.charging))
                    Txt { text: modelData.label; font.pixelSize: 12; color: TaosStyle.textSecondary; Accessible.ignored: true }
                    Txt {
                        width: parent.width
                        elide: Text.ElideRight
                        wrapMode: Text.NoWrap
                        text: modelData.level < 0 ? qsTr("Not available") : modelData.level + "%"
                        font.pixelSize: modelData.level < 0 ? 13 : 16
                        font.weight: modelData.level < 0 ? Font.Normal : Font.DemiBold
                        color: modelData.level < 0 ? TaosStyle.textTertiary : modelData.level <= 10 ? TaosStyle.danger : TaosStyle.text
                        Accessible.ignored: true
                    }
                    Txt {
                        visible: modelData.level >= 0 && modelData.charging
                        text: qsTr("Charging")
                        font.pixelSize: 12
                        color: TaosStyle.accent
                        Accessible.ignored: true
                    }
                }
            }
        }
    }
    // Noise control: the modes this model has, as one segmented choice.
    Item {
        id: noise
        visible: g.ready && g.ap.modes.length > 0
        width: parent.width
        height: visible ? grid.implicitHeight + 22 : 0
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 } height: 1; color: TaosStyle.hairline }
        GridLayout {
            id: grid
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 16; rightMargin: 16 }
            columns: g.narrow ? 1 : 2
            columnSpacing: 16
            rowSpacing: 8
            Txt { Layout.fillWidth: true; text: qsTr("Noise control") }
            // Narrow: the four choices do not fit in a row, so they become a list to pick from.
            Picker {
                visible: g.narrow
                Layout.fillWidth: true
                label: qsTr("Noise control")
                model: g.ap.modes.map(function (m) { return { value: m, label: g.ap.modeLabel(m) } })
                textRole: "label"
                currentIndex: g.ap.modes.indexOf(g.ap.pendingMode.length > 0 ? g.ap.pendingMode : g.ap.mode)
                onActivated: function (i) { const v = g.ap.modes[i]; if (v !== g.ap.mode) g.ap.setMode(v) }
            }
            Segmented {
                objectName: "settingsAirPodsModes"
                visible: !g.narrow
                Layout.alignment: Qt.AlignRight
                label: qsTr("Noise control")
                options: g.ap.modes.map(function (m) { return { value: m, label: g.ap.modeLabel(m) } })
                current: g.ap.pendingMode.length > 0 ? g.ap.pendingMode : g.ap.mode
                onPicked: function (v) { if (v !== current) g.ap.setMode(v) }
            }
        }
    }
    SRow {
        visible: g.ready && g.ap.conversationSupported
        title: qsTr("Conversation awareness")
        note: qsTr("Lowers media and lets voices in when you start speaking.")
        Toggle { label: qsTr("Conversation awareness"); checked: g.ap.conversation; onFlipped: (on) => g.ap.setConversation(on) }
    }
    SRow {
        visible: g.ready
        title: qsTr("Pause when taken out")
        note: qsTr("Media pauses when a pod leaves your ear and plays again when it is back.")
        Toggle { label: qsTr("Pause when taken out"); checked: g.ap.autoPause; onFlipped: (on) => g.ap.setAutoPause(on) }
    }
    // Name: on the AirPods themselves, and in Bluetooth.
    Item {
        visible: g.ready
        width: parent.width
        height: visible ? nameGrid.implicitHeight + 22 : 0
        GridLayout {
            id: nameGrid
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 16; rightMargin: 16 }
            columns: g.narrow ? 1 : 3
            columnSpacing: 8
            rowSpacing: 8
            Txt { Layout.fillWidth: true; text: qsTr("Name") }
            C.TextField {
                id: nameField
                Layout.preferredWidth: g.narrow ? -1 : 200
                Layout.fillWidth: g.narrow
                text: g.ap.name
                maximumLength: 32
                color: TaosStyle.text
                selectionColor: TaosStyle.selection
                font.family: "Inter"
                font.pixelSize: TaosStyle.bodySize
                Accessible.name: qsTr("AirPods name")
                background: Rectangle {
                    radius: 7; color: TaosStyle.track
                    border.width: nameField.activeFocus ? 2 : 1
                    border.color: nameField.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                }
                onAccepted: if (text.trim().length > 0 && text.trim() !== g.ap.name) g.ap.rename(text)
            }
            Btn {
                text: qsTr("Rename")
                enabled: nameField.text.trim().length > 0 && nameField.text.trim() !== g.ap.name
                onClicked: g.ap.rename(nameField.text)
            }
        }
    }
    Txt {
        visible: g.ap.errorText.length > 0
        width: parent.width
        leftPadding: 16; rightPadding: 16; topPadding: 8; bottomPadding: 10
        text: g.ap.errorText
        color: TaosStyle.danger
        Accessible.role: Accessible.AlertMessage
    }
}
