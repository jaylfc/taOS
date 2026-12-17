// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop
import "Fmt.js" as Fmt

// What needs the person: decisions waiting for an answer, then the newest notifications.
GlassCard {
    id: w
    widgetId: "attention"
    title: qsTr("Needs you")
    summary: Board.summaries["attention"] || ""
    trailing: Feed.live ? qsTr("Live") : ""
    readonly property int maxDecisions: 3
    readonly property int maxNotes: 4

    Column {
        width: parent.width
        spacing: Math.round(6 * w.s)
        Label {
            visible: Feed.state === 2 || Feed.state === 3
            width: parent.width
            wrapMode: Text.WordWrap
            role: "secondary"
            text: Feed.state === 2 ? qsTr("Sign in to taOS to see decisions and notifications.") : qsTr("Cannot reach the taOS controller. Trying again.")
        }
        Column {
            visible: Feed.state < 2
            width: parent.width
            spacing: Math.round(6 * w.s)
            // Nothing waiting is a quiet line, not a big zero.
            Label {
                visible: Feed.loaded && Feed.decisions.length === 0
                role: "secondary"
                text: qsTr("No decisions waiting")
            }
            Row {
                visible: Feed.decisions.length > 0
                spacing: Math.round(10 * w.s)
                Label { role: "data"; font.pixelSize: Style.fontSize * 2; text: Feed.loaded ? Feed.decisions.length : ""; color: Feed.decisions.length > 0 ? Style.attention : Style.text }
                Label {
                    anchors.baseline: parent.children[0].baseline
                    role: "secondary"
                    text: Feed.decisions.length === 1 ? qsTr("decision waiting") : qsTr("decisions waiting")
                }
            }
            Repeater {
                model: Feed.decisions.slice(0, w.maxDecisions)
                RowLine {
                    required property var modelData
                    dot: modelData.priority === "high" || modelData.priority === "urgent" ? "warning" : "accent"
                    text: modelData.question
                    detail: (modelData.from ? qsTr("From %1").arg(modelData.from) + " · " : "") + Fmt.since(modelData.created)
                }
            }
            Label {
                visible: Feed.decisions.length > w.maxDecisions
                role: "caption"
                text: qsTr("and %1 more in Decisions").arg(Feed.decisions.length - w.maxDecisions)
            }
            Rectangle { width: parent.width; height: 1; color: Style.hairline; visible: Feed.notifications.length > 0 }
            Label {
                role: "caption"
                visible: Feed.notifications.length > 0
                text: Feed.unreadCount === 1 ? qsTr("1 unread notification") : qsTr("%1 unread notifications").arg(Feed.unreadCount)
            }
            Repeater {
                model: Feed.notifications.slice(0, w.maxNotes)
                RowLine {
                    required property var modelData
                    dot: modelData.level === "error" ? "danger" : modelData.level === "warning" ? "warning" : modelData.read ? "idle" : "accent"
                    text: modelData.title
                    detail: modelData.message
                    value: Fmt.since(modelData.time)
                }
            }
            Label {
                visible: Feed.loaded && Feed.decisions.length === 0 && Feed.notifications.length === 0
                role: "secondary"
                text: qsTr("All clear. Nothing needs you.")
            }
        }
    }
}
