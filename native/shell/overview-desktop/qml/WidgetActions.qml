// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop

// Shortcuts to the places people go from here.
GlassCard {
    id: w
    widgetId: "actions"
    title: qsTr("Quick actions")
    summary: Board.summaries["actions"] || ""
    trailing: qsTr("Meta+Alt+O toggles")
    Flow {
        width: parent.width
        spacing: Math.round(8 * w.s)
        Repeater {
            model: Actions.actions
            ActionButton {
                required property var modelData
                actionId: modelData.id
                label: modelData.label
                hint: modelData.hint
                onActivated: Actions.run(modelData.id)
            }
        }
    }
}
