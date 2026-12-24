// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop

// Shortcuts to the places people go from here.
GlassCard {
    id: w
    widgetId: "actions"
    title: qsTr("Quick actions")
    summary: Board.summaries["actions"] || ""
    // An even grid of equal buttons (three across, two across on a narrow card): no button left alone on a row.
    Grid {
        id: grid
        width: parent.width
        // One row when the buttons fit, otherwise balanced rows (five buttons: three and two, never four and one).
        readonly property int maxCols: Math.max(1, Math.floor((width + spacing) / (Math.round(104 * w.s) + spacing)))
        readonly property int count: Actions.actions.length
        columns: count <= maxCols ? count : Math.ceil(count / Math.ceil(count / maxCols))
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
