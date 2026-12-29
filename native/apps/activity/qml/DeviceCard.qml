// SPDX-License-Identifier: AGPL-3.0-or-later
// One worker: name, address, tier and state, its hardware, backends and capabilities.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0

Panel {
    id: card
    property var worker
    readonly property var caps: worker.capabilities || []

    function hardware(w) {
        const hw = w.hardware || {}
        const cpu = hw.cpu && hw.cpu.model ? hw.cpu.model.split("@")[0].trim() : ""
        return [cpu || qsTr("Unknown processor"), hw.ram_mb ? qsTr("%1 GB memory").arg(Math.round(hw.ram_mb / 1024)) : "",
                Fmt.hardwareLabel("gpu", hw), Fmt.hardwareLabel("npu", hw)].filter(function (s) { return !!s }).join(", ")
    }

    Accessible.role: Accessible.Grouping
    Accessible.name: worker.label
    Accessible.description: qsTr("Status: %1").arg(worker.stateLabel)

    // On a narrow card the name keeps the whole line and the pills go below it.
    readonly property bool narrow: width < 480

    GridLayout {
        Layout.fillWidth: true
        columns: card.narrow ? 2 : 3
        columnSpacing: Look.space3; rowSpacing: Look.space1
        Avatar { filled: true; glyph: "server"; size: Look.discRow; agentColor: Look.fillHue("teal"); offline: card.worker.state !== 0 }
        Column {
            Layout.fillWidth: true
            TaosText { objectName: "deviceName_" + card.worker.name; width: parent.width; text: card.worker.label; font.weight: Font.DemiBold
                       wrapMode: Text.Wrap } // no cap: "this computer" comes last and must never be cut
            TaosText { width: parent.width; visible: text !== ""; text: card.worker.shortHost || ""; elide: Text.ElideRight
                       font.pixelSize: Look.small; color: Look.textTertiary }
        }
        Row {
            spacing: Look.space3
            Layout.row: card.narrow ? 1 : 0
            Layout.column: card.narrow ? 1 : 2
            Chip { visible: !!card.worker.tier_id; text: card.worker.tier_id || ""; mono: true
                   accessibleName: qsTr("Hardware tier: %1").arg(card.worker.tier_id) }
            Chip { text: card.worker.stateLabel
                   tone: card.worker.state === 0 ? "success" : card.worker.state === 1 ? "warning" : card.worker.state === 2 ? "danger" : "neutral"
                   accessibleName: qsTr("Status: %1").arg(card.worker.stateLabel) }
        }
    }
    TaosText { visible: !!card.worker.hardware; text: card.hardware(card.worker); Layout.fillWidth: true; wrapMode: Text.Wrap
               font.pixelSize: Look.small; color: Look.textSecondary }
    Flow {
        Layout.fillWidth: true; spacing: Look.space1 + 2
        TaosText { visible: card.worker.backends.length === 0; text: qsTr("No backends loaded")
                   font.pixelSize: Look.small; color: Look.textTertiary }
        Repeater { model: card.worker.backends; Chip { required property var modelData; text: modelData.display } }
    }
    Flow {
        Layout.fillWidth: true; spacing: Look.space1 + 2
        TaosText { visible: card.caps.length === 0 && card.worker.latent.length === 0; text: qsTr("No capabilities yet")
                   font.pixelSize: Look.small; color: Look.textTertiary }
        Repeater { model: card.caps; Chip { required property var modelData; text: modelData; tone: "success"
                                            accessibleName: qsTr("Current capability: %1").arg(modelData) } }
    }
    Flow {
        visible: card.worker.latent.length > 0
        Layout.fillWidth: true; spacing: Look.space1 + 2
        TaosText { text: qsTr("Could also run:"); font.pixelSize: Look.small; color: Look.textTertiary }
        Repeater { model: card.worker.latent; Chip { required property var modelData; text: modelData
                                                     accessibleName: qsTr("Potential capability: %1").arg(modelData) } }
    }
}
