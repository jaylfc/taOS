// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// What the controller says about an agent, as small label-over-value pairs that wrap.
Flow {
    id: facts
    property var dir: null
    property var agent: ({})
    property var device: ({})
    property bool isTaos: false
    spacing: Look.space4
    // the wide gap between two pairs on a line
    readonly property int gutter: 40

    function row(label, value) { return { label: label, value: value } }
    readonly property var items: {
        const a = agent || ({}), d = device, c = a.container || null
        const out = []
        if (isTaos) {
            out.push(row(qsTr("Runs on"), qsTr("%1, built in. It cannot be stopped or deleted.").arg(dir.controllerLabel)))
            out.push(row(qsTr("App"), a.framework || qsTr("Not reported")))
            out.push(row(qsTr("Model"), a.model || qsTr("Not chosen")))
            out.push(row(qsTr("Permitted models"), (a.permitted_models && a.permitted_models.length) ? a.permitted_models.join(", ") : qsTr("None listed")))
            return out
        }
        if (a.deployed === false) {
            if (a.machine) out.push(row(qsTr("Runs on"), a.machine))
            if (a.framework) out.push(row(qsTr("App"), a.framework))
            if (dir.isAdmin && a.owner_id) out.push(row(qsTr("Owner"), a.owner_id))
            return out
        }
        out.push(row(qsTr("Runs on"), (d.isController ? d.label : (d.label || qsTr("Unknown")) + ", " + Tone.deviceKindLabel(d.kind || "")) + ", " + Tone.reachWord(d.reach || "")))
        out.push(row(qsTr("App"), a.framework || qsTr("Not set")))
        out.push(row(qsTr("Model"), a.model || qsTr("Not set")))
        out.push(row(qsTr("Address"), a.host || qsTr("Not reported")))
        out.push(row(qsTr("Container"), c ? (c.name + ", " + c.status + (c.ip ? ", " + c.ip : "") + (c.memory_mb ? ", " + Math.round(c.memory_mb) + " MB" : "") + (c.cpu_cores ? ", " + c.cpu_cores + " cores" : "")) : qsTr("No container reported")))
        out.push(row(qsTr("Memory entries"), Number(a.vectors || 0).toLocaleString(Qt.locale(), "f", 0)))
        if (dir.isAdmin) out.push(row(qsTr("Owner"), a.owner_id || qsTr("Not attributed")))
        return out
    }

    Repeater {
        model: facts.items
        delegate: Item {
            id: pair
            required property var modelData
            required property int index
            width: Math.min(facts.width, Math.ceil(Math.max(label.implicitWidth, value.implicitWidth))
                            + (index < facts.items.length - 1 ? facts.gutter - facts.spacing : 0))
            height: label.height + value.height + 1
            Accessible.role: Accessible.StaticText
            Accessible.name: modelData.label + ": " + modelData.value
            TaosText { id: label; text: pair.modelData.label; font.pixelSize: Look.small; font.weight: Font.Medium
                       color: Look.textTertiary }
            TaosText { id: value; y: label.height + 1; width: pair.width; text: pair.modelData.value
                       wrapMode: Text.Wrap; font.weight: Font.Medium }
        }
    }
}
