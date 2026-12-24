// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop

// The person's agents and what each is doing.
GlassCard {
    id: w
    widgetId: "agents"
    title: qsTr("Agents")
    summary: Board.summaries["agents"] || ""
    readonly property int maxRows: 7
    function word(s) {
        return s === "running" ? qsTr("Running") : s === "paused" ? qsTr("Paused") : s === "stopped" ? qsTr("Stopped")
             : s === "error" || s === "failed" ? qsTr("Needs attention") : s.length ? s.charAt(0).toUpperCase() + s.slice(1) : qsTr("Unknown")
    }
    Column {
        width: parent.width
        spacing: Math.round(4 * w.s)
        Label {
            visible: Feed.state >= 2 || (Feed.loaded && Feed.agents.length === 0)
            width: parent.width; wrapMode: Text.WordWrap; role: "secondary"
            text: Feed.state === 2 ? qsTr("Sign in to taOS to see your agents.")
                : Feed.state === 3 ? qsTr("Cannot reach the taOS controller.")
                : qsTr("No agents yet. Deploy one from the Agents app.")
        }
        Repeater {
            model: Feed.agents.slice(0, w.maxRows)
            RowLine {
                required property var modelData
                dot: modelData.status === "running" ? "ok" : modelData.status === "paused" ? "idle" : "warning"
                text: modelData.name
                detail: [modelData.framework, modelData.model].filter(function (x) { return x && x.length }).join(" · ")
                value: w.word(modelData.status)
            }
        }
        Label {
            visible: Feed.agents.length > w.maxRows
            role: "caption"
            text: qsTr("and %1 more").arg(Feed.agents.length - w.maxRows)
        }
    }
}
