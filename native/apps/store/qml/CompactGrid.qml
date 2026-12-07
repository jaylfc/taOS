// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Compact rows in two columns (one when narrow): icon, name, one line, Get. Arrow keys move between rows.
Item {
    id: root
    property var engine
    property var items: []
    property int maxItems: 1000
    property string tag: "row"
    signal openDetail(string id)
    readonly property int columns: width < 720 ? 1 : Math.max(2, Math.min(4, Math.floor((width + Look.space5) / (440 + Look.space5))))   // rows stay compact: the action sits near the name
    readonly property int shown: Math.min(items.length, maxItems)
    readonly property real colGap: Look.space5
    readonly property real cellWidth: Math.floor((width - (columns - 1) * colGap) / columns)
    implicitHeight: grid.height
    height: implicitHeight

    function focusCell(i) { const c = rep.itemAt(i); if (c) c.forceActiveFocus(Qt.TabFocusReason) }

    StableModel { id: stable; source: root.items.slice(0, root.shown) }

    Grid {   // not a GridLayout: spare width must not stretch a lone row across the window
        id: grid
        columns: root.columns
        columnSpacing: root.colGap; rowSpacing: Look.space1
        Repeater {
            id: rep
            model: stable.value
            delegate: CompactRow {
                id: row
                required property var modelData
                required property int index
                width: root.cellWidth
                height: implicitHeight
                objectName: root.tag + "-" + modelData.id
                name: modelData.name
                tagline: (modelData.tagline ? modelData.tagline : modelData.description) + ""
                letter: modelData.letter ? modelData.letter : ""
                iconUrl: modelData.iconUrl ? modelData.iconUrl : ""
                stars: modelData.starsText ? modelData.starsText : ""
                trailing: Component {
                    GetButton { engine: root.engine; entry: row.modelData; onReview: root.openDetail(row.modelData.id) }
                }
                onOpen: root.openDetail(modelData.id)
                Keys.onRightPressed: root.focusCell(index + 1)
                Keys.onLeftPressed: root.focusCell(index - 1)
                Keys.onDownPressed: root.focusCell(index + root.columns)
                Keys.onUpPressed: root.focusCell(index - root.columns)
            }
        }
    }
}
