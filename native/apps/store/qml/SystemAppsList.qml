// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The programs of Flathub and Debian below the rows of a page, in the same columns. Thousands of them: only the rows
// near the window exist. The page scrolls; the grid inside stays in the window and shows the part that belongs there.
Item {
    id: root
    property var engine
    property var apps: null            // SystemAppsModel
    property Flickable flick: null     // the page
    property real startY: 0             // where this list begins in the page
    signal openDetail(string id)

    readonly property real colGap: Look.space5
    readonly property real gridWidth: width + 2 * Look.storeCellPad
    // the same columns as CompactGrid
    readonly property int columns: Math.max(1, Math.floor((gridWidth + colGap) / (Look.storeRowMin + colGap)),
                                            Math.ceil((gridWidth + colGap) / (Look.storeRowMax + colGap)))
    readonly property real cellWidth: Math.floor((gridWidth - (columns - 1) * colGap) / columns)
    readonly property int count: apps ? apps.count : 0
    readonly property real rowHeight: measure.implicitHeight
    implicitHeight: Math.ceil(count / columns) * rowHeight

    // every row has the same three lines, so one tells the height of all
    AppRow { id: measure; visible: false; enabled: false; width: root.cellWidth; showSource: true
             entry: ({ name: "A", tagline: "A", kind: "sysapp", sourceLabel: "A" }) }

    function focusCell(i) {
        if (i < 0 || i >= count) return
        show(i)
        grid.forceLayout()
        const c = grid.itemAtIndex(i)
        if (c) c.forceActiveFocus(Qt.TabFocusReason)
    }
    function show(i) {   // scrolls the page until the row is in the window
        const y = startY + Math.floor(i / columns) * rowHeight
        const last = Math.max(0, flick.contentHeight - flick.height)
        if (y < flick.contentY) flick.contentY = Math.max(0, y)
        else if (y + rowHeight > flick.contentY + flick.height) flick.contentY = Math.min(last, y + rowHeight - flick.height)
    }

    GridView {
        id: grid
        objectName: "systemAppsGrid"
        x: -Look.storeCellPad
        y: root.flick ? Math.max(0, Math.min(root.flick.contentY - root.startY, root.height - height)) : 0
        width: root.columns * cellWidth
        height: Math.min(root.height, root.flick ? root.flick.height : 0)
        interactive: false
        keyNavigationEnabled: false
        highlightFollowsCurrentItem: false
        reuseItems: true
        cellWidth: root.cellWidth + root.colGap
        cellHeight: Math.max(1, root.rowHeight)
        model: root.apps
        Binding { target: grid; property: "contentY"; value: grid.y }
        delegate: AppRow {
            required property var model
            required property int index
            width: root.cellWidth
            height: root.rowHeight
            objectName: "sysrow-" + model.entry.id
            engine: root.engine
            showSource: true
            entry: model.entry
            ruled: true
            onOpen: root.openDetail(entry.id)
            onReview: root.openDetail(entry.id)
            onActiveFocusChanged: if (activeFocus) { grid.currentIndex = index; root.show(index) }   // the current row is not taken away
            Keys.onRightPressed: root.focusCell(index + 1)
            Keys.onLeftPressed: root.focusCell(index - 1)
            Keys.onDownPressed: root.focusCell(index + root.columns)
            Keys.onUpPressed: root.focusCell(index - root.columns)
        }
    }
}
