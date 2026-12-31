// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// Rows of apps in as many columns as the width holds. The grid reaches one cell padding past each side, so the icons
// line up with the headings and a hovered row has room round it. Arrow keys move between rows.
Item {
    id: root
    property var engine
    property var items: []
    property bool showSource: false   // a small line says where each app comes from
    property int maxItems: 1000
    property string tag: "row"
    signal openDetail(string id)
    readonly property real colGap: Look.space5
    readonly property real gridWidth: width + 2 * Look.storeCellPad
    // two columns from the width of two readable rows, and never a row so wide that its button is far from its name
    readonly property int columns: Math.max(1, Math.floor((gridWidth + colGap) / (Look.storeRowMin + colGap)),
                                            Math.ceil((gridWidth + colGap) / (Look.storeRowMax + colGap)))
    readonly property int shown: Math.min(items.length, maxItems)
    readonly property real cellWidth: Math.floor((gridWidth - (columns - 1) * colGap) / columns)
    implicitHeight: grid.height
    height: implicitHeight

    function focusCell(i) { const c = rep.itemAt(i); if (c) c.forceActiveFocus(Qt.TabFocusReason) }

    StableModel { id: stable; source: root.items.slice(0, root.shown) }

    Grid {   // not a GridLayout: spare width must not stretch a lone row across the window
        id: grid
        x: -Look.storeCellPad
        columns: root.columns
        columnSpacing: root.colGap; rowSpacing: 0
        Repeater {
            id: rep
            model: stable.value
            delegate: AppRow {
                id: row
                required property var modelData
                required property int index
                width: root.cellWidth
                height: implicitHeight
                objectName: root.tag + "-" + modelData.id
                engine: root.engine
                showSource: root.showSource
                entry: modelData
                ruled: index >= root.columns
                onOpen: root.openDetail(modelData.id)
                onReview: root.openDetail(modelData.id)
                Keys.onRightPressed: root.focusCell(index + 1)
                Keys.onLeftPressed: root.focusCell(index - 1)
                Keys.onDownPressed: root.focusCell(index + root.columns)
                Keys.onUpPressed: root.focusCell(index - root.columns)
            }
        }
    }
}
