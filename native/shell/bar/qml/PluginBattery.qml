// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A plugin's battery row: one to three cells (left, right, case), each a level key and a charging key.
Row {
    id: row
    property var face: null
    property var spec: ({})
    readonly property var cells: spec.cells || []
    objectName: "plugin_battery"
    height: 46
    Repeater {
        model: row.cells
        delegate: BudBattery {
            required property var modelData
            objectName: "cell_" + modelData.level
            width: row.width / Math.max(1, row.cells.length)
            label: modelData.label
            level: row.face && row.face.revision >= 0 ? row.face.num(modelData.level, -1) : -1
            charging: row.face && row.face.revision >= 0 && modelData.charging ? row.face.flag(modelData.charging) : false
        }
    }
}
