// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Shared GPU placement editor (used by taOStask and AI Settings).
// Lets an admin choose "Any card" or specific graphics cards, shows the live
// plain-English effect sentence, and reveals an optional memory limit for models.
Item {
    id: root
    property string subjectName: ""
    property string subjectKind: "engine"      // engine | app | model
    property var devices: []                   // [{uuid, index, shortName, memoryLine, connected}]
    property bool anyCard: true
    property var selectedGpus: []
    property int ramLimitMib: -1
    property bool readOnly: false
    property string saveError: ""
    property string customEffectText: ""

    signal saveRequested(bool anyCard, var gpus, int ramLimitMib)
    signal resetRequested()

    property bool draftAnyCard: anyCard
    property var draftGpus: selectedGpus ? selectedGpus.slice() : []
    property string draftRamGb: ramLimitMib > 0 ? String(Math.round(ramLimitMib / 1024 * 10) / 10) : ""
    property bool showAdvanced: false
    property string localError: ""
    readonly property string effectiveError: localError !== "" ? localError : saveError

    onAnyCardChanged: draftAnyCard = anyCard
    onSelectedGpusChanged: draftGpus = selectedGpus ? selectedGpus.slice() : []
    onRamLimitMibChanged: {
        draftRamGb = ramLimitMib > 0 ? String(Math.round(ramLimitMib / 1024 * 10) / 10) : ""
        localError = ""
    }

    implicitHeight: col.implicitHeight
    implicitWidth: 360

    function isCardChecked(uuid) {
        for (let i = 0; i < draftGpus.length; i++) {
            if (draftGpus[i] === uuid) return true
        }
        return false
    }

    function toggleCard(uuid, checked) {
        const next = []
        for (let i = 0; i < draftGpus.length; i++) {
            if (draftGpus[i] !== uuid) next.push(draftGpus[i])
        }
        if (checked) next.push(uuid)
        draftGpus = next
    }

    function computedEffect() {
        if (customEffectText !== "") return customEffectText
        const name = subjectName !== "" ? subjectName : qsTr("This item")
        if (draftAnyCard || draftGpus.length === 0)
            return qsTr("%1 can use any graphics card. taOS picks one with room.").arg(name)
        const names = []
        let offline = 0
        for (let i = 0; i < draftGpus.length; i++) {
            const id = draftGpus[i]
            let found = false
            for (let j = 0; j < devices.length; j++) {
                const d = devices[j]
                if (d.uuid === id || String(d.index) === id) {
                    found = true
                    names.push(d.shortName || d.name || id)
                    if (d.connected === false) offline++
                    break
                }
            }
            if (!found) offline++
        }
        if (offline === draftGpus.length)
            return qsTr("%1 is set to a card that is not connected. Tasks for it will not run until you change this.").arg(name)
        if (names.length === 1)
            return qsTr("%1 will only run on %2. If that card is busy, its tasks wait.").arg(name).arg(names[0])
        return qsTr("%1 can use %2, whichever has room first.").arg(name).arg(names.join(qsTr(" or ")))
    }

    function commitSave() {
        localError = ""
        let limitMib = -1
        if (subjectKind === "model" && draftRamGb.trim() !== "") {
            const parsed = Number(draftRamGb.trim())
            if (!isFinite(parsed) || isNaN(parsed) || parsed <= 0) {
                localError = qsTr("Enter a positive number in GB, or leave blank for no limit.")
                return
            }
            limitMib = Math.round(parsed * 1024)
        }
        const effectiveAny = draftAnyCard || draftGpus.length === 0
        root.saveRequested(effectiveAny, effectiveAny ? [] : draftGpus.slice(), limitMib)
    }

    ColumnLayout {
        id: col
        anchors { left: parent.left; right: parent.right }
        spacing: Look.space4

        // Mode choice
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            TaosText {
                text: qsTr("Where it can run")
                font.pixelSize: Look.body
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }

            Segmented {
                Layout.fillWidth: true
                enabled: !root.readOnly
                accessibleName: qsTr("Card choice mode")
                model: [
                    { id: "any", text: qsTr("Any card") },
                    { id: "pick", text: qsTr("Choose cards") }
                ]
                currentId: root.draftAnyCard ? "any" : "pick"
                onActivated: function(id) {
                    root.draftAnyCard = (id === "any")
                    if (!root.draftAnyCard && root.draftGpus.length === 0 && root.devices.length > 0)
                        root.draftGpus = [root.devices[0].uuid]
                }
            }
        }

        // Card checkboxes when choosing specific cards
        ColumnLayout {
            Layout.fillWidth: true
            visible: !root.draftAnyCard
            spacing: Look.space2

            Repeater {
                model: root.devices
                delegate: GlassPanel {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: cardRow.implicitHeight + Look.space3 * 2
                    radius: Look.radiusControl
                    RowLayout {
                        id: cardRow
                        anchors { fill: parent; margins: Look.space3 }
                        spacing: Look.space3
                        TaosCheck {
                            enabled: !root.readOnly
                            checked: root.isCardChecked(modelData.uuid)
                            text: modelData.shortName || modelData.name
                            accessibleName: (modelData.shortName || modelData.name) + ", " + (modelData.memoryLine || "")
                            onToggled: root.toggleCard(modelData.uuid, checked)
                            Layout.fillWidth: true
                        }
                        TaosText {
                            text: modelData.memoryLine || ""
                            font.pixelSize: Look.small
                            color: Look.textSecondary
                            tabular: true
                        }
                        Chip {
                            visible: modelData.connected === false
                            text: qsTr("Not connected")
                            tone: "warning"
                        }
                    }
                }
            }

            TaosText {
                visible: root.devices.length === 0
                text: qsTr("No graphics cards found on this machine.")
                font.pixelSize: Look.body
                color: Look.textSecondary
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        // Plain-language live effect sentence
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: effectRow.implicitHeight + Look.space3 * 2
            radius: Look.radiusControl
            color: Look.field
            border.width: 1
            border.color: Look.hairline
            RowLayout {
                id: effectRow
                anchors { fill: parent; margins: Look.space3 }
                spacing: Look.space2
                Glyph { name: "info"; size: 15; color: Look.textSecondary; Layout.alignment: Qt.AlignTop }
                TaosText {
                    Layout.fillWidth: true
                    text: root.computedEffect()
                    font.pixelSize: Look.body
                    color: Look.text
                    wrapMode: Text.Wrap
                }
            }
        }

        // Advanced memory limit (models only, collapsed by default)
        ColumnLayout {
            Layout.fillWidth: true
            visible: root.subjectKind === "model"
            spacing: Look.space2

            TaosButton {
                variant: "ghost"
                compact: true
                text: root.showAdvanced ? qsTr("Hide advanced") : qsTr("Advanced")
                glyph: root.showAdvanced ? "chevron-up" : "chevron-down"
                onClicked: root.showAdvanced = !root.showAdvanced
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: root.showAdvanced
                spacing: Look.space1

                TaosText {
                    text: qsTr("Memory limit (GB)")
                    font.pixelSize: Look.body
                    font.weight: Font.Medium
                    color: Look.textSecondary
                }
                TaosField {
                    Layout.fillWidth: true
                    enabled: !root.readOnly
                    text: root.draftRamGb
                    placeholderText: qsTr("No limit")
                    accessibleName: qsTr("Memory limit in gigabytes")
                    onTextEdited: {
                        root.draftRamGb = text
                        root.localError = ""
                    }
                }
                TaosText {
                    text: qsTr("Leave blank to let this model use as much memory as the card has.")
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }
        }

        // Inline error
        TaosText {
            visible: root.effectiveError !== ""
            Layout.fillWidth: true
            text: root.effectiveError
            font.pixelSize: Look.body
            color: Look.danger
            wrapMode: Text.Wrap
        }

        // Actions
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            visible: !root.readOnly

            TaosButton {
                variant: "primary"
                text: qsTr("Save")
                onClicked: root.commitSave()
            }
            TaosButton {
                variant: "ghost"
                text: qsTr("Reset to any card")
                onClicked: {
                    root.draftAnyCard = true
                    root.draftGpus = []
                    root.draftRamGb = ""
                    root.localError = ""
                    root.resetRequested()
                }
            }
            Item { Layout.fillWidth: true }
        }
    }
}
