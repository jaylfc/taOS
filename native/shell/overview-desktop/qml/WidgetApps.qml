// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop

// Open apps, grouped by where they run: this computer, then each app group.
GlassCard {
    id: w
    widgetId: "apps"
    title: qsTr("Running apps")
    summary: Board.summaries["apps"] || ""
    Column {
        width: parent.width
        spacing: Math.round(12 * w.s)
        Label {
            visible: Apps.groups.length === 0
            role: "secondary"
            text: qsTr("No apps open")
        }
        Repeater {
            model: Apps.groups
            Column {
                required property var modelData
                width: parent.width
                spacing: Math.round(6 * w.s)
                Label {
                    role: "caption"
                    text: modelData.kind === "host" ? qsTr("This computer")
                          : modelData.kind === "group" ? qsTr("App group: %1").arg(modelData.label)
                          : modelData.kind === "unknown" ? qsTr("Place not known") : modelData.label
                }
                Flow {
                    width: parent.width
                    spacing: Math.round(6 * w.s)
                    Repeater {
                        model: modelData.apps
                        ActionButton {
                            required property var modelData
                            actionId: "app"
                            label: modelData.name + (modelData.windows > 1 ? "  " + modelData.windows : "")
                            hint: qsTr("Bring %1 to the front").arg(modelData.name)
                            onActivated: Apps.focus(modelData.firstId)
                        }
                    }
                }
            }
        }
    }
}
