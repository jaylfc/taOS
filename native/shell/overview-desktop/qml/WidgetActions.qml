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
    // An even grid of equal buttons (three across, two across on a narrow card): no button left alone on a row.
    Grid {
        id: grid
        width: parent.width
        columns: width >= 420 * w.s ? 3 : 2
        spacing: Math.round(8 * w.s)
        readonly property real cellW: (width - (columns - 1) * spacing) / columns
        Repeater {
            model: Actions.actions
            ActionButton {
                required property var modelData
                width: grid.cellW
                actionId: modelData.id
                label: modelData.label
                hint: modelData.hint
                onActivated: Actions.run(modelData.id)
            }
        }
    }
}
