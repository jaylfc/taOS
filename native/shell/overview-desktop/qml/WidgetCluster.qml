// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop
import "Fmt.js" as Fmt

// The computers in the cluster and how each is doing.
GlassCard {
    id: w
    widgetId: "cluster"
    title: qsTr("Cluster")
    summary: Board.summaries["cluster"] || ""
    Column {
        width: parent.width
        spacing: Math.round(10 * w.s)
        Label {
            visible: Feed.state >= 2 || (Feed.loaded && Feed.workers.length === 0)
            width: parent.width; wrapMode: Text.WordWrap; role: "secondary"
            text: Feed.state === 2 ? qsTr("Sign in to taOS to see the cluster.")
                : Feed.state === 3 ? qsTr("Cannot reach the taOS controller.")
                : qsTr("Only this computer so far. Add one from the Cluster app.")
        }
        Repeater {
            model: Feed.workers
            Column {
                required property var modelData
                width: parent.width
                spacing: Math.round(5 * w.s)
                RowLine {
                    dot: modelData.online ? "ok" : "danger"
                    strong: modelData.self
                    text: modelData.name + (modelData.self ? "  " + qsTr("This computer") : "")
                    detail: [modelData.ramBytes > 0 ? qsTr("%1 memory").arg(Fmt.bytes(modelData.ramBytes)) : "",
                             modelData.gpus > 0 ? (modelData.gpus === 1 ? qsTr("1 graphics card") : qsTr("%1 graphics cards").arg(modelData.gpus)) : "",
                             modelData.platform].filter(function (x) { return x && x.length }).join(" · ")
                    value: modelData.online ? (modelData.load >= 0 ? qsTr("load %1%").arg(Math.round(modelData.load * 100)) : qsTr("Online"))
                                            : qsTr("Offline, seen %1").arg(Fmt.ago(modelData.lastSeenSecs))
                }
                Meter {
                    visible: modelData.online && modelData.load >= 0
                    x: Math.round(18 * w.s)
                    width: parent.width - x
                    value: modelData.load * 100
                    label: qsTr("%1 load").arg(modelData.name)
                }
            }
        }
    }
}
