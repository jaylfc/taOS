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

    readonly property string place: deviceKind === "controller" ? qsTr("this device") : deviceName
    readonly property string words: {
        const first = busyLabel !== "" ? busyLabel + "..." : Tone.stateLabel(agentState)
        const line = qsTr("%1 on %2").arg(first).arg(place)
        return deviceReach === "offline" ? qsTr("%1, offline").arg(line) : line
    }

    personKey: agentName
    status: errorText !== "" ? qsTr("Action failed. %1").arg(words) : words
    attention: agentState === "error" || errorText !== ""
    offline: deviceReach === "offline"
    labels: ownerName !== "" ? [{ text: ownerName, tone: "grey" }] : []
}
