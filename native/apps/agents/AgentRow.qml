// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// One agent in the list: the shared person row, with its state and where it runs
// said in words as the status line.
PersonRow {
    id: row
    property string agentName: ""
    property string agentState: ""
    property string busyLabel: ""
    property string errorText: ""
    property string deviceName: ""
    property string deviceKind: ""
    property string deviceReach: ""
    property string ownerName: ""
    property string colourName: ""
    property var agentLabels: []

    readonly property string words: {
        const first = busyLabel !== "" ? busyLabel + "..." : Tone.stateLabel(agentState)
        if (deviceName === "")
            return first
        const line = qsTr("%1 on %2").arg(first).arg(deviceName)
        return deviceReach === "offline" ? qsTr("%1, offline").arg(line) : line
    }

    personKey: agentName
    agentColor: colourName !== "" ? Look.hue(colourName) : "transparent"
    wrapWords: true
    status: errorText !== "" ? qsTr("Action failed. %1").arg(words) : words
    problem: agentState === "error" || errorText !== ""
    offline: deviceReach === "offline"
    labels: {
        const out = []
        if (agentLabels && agentLabels.length > 0) {
            for (let i = 0; i < agentLabels.length; i++) {
                const l = agentLabels[i]
                if (l && l.text)
                    out.push({ text: l.text, tone: l.tone || (l.colour ? l.colour : "grey") })
            }
        }
        if (ownerName !== "")
            out.push({ text: ownerName, tone: "grey" })
        return out
    }
}
