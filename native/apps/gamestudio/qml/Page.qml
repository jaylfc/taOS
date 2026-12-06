// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A room's scrolling page: one column of content, held to the content cap and centred when the room is wider
// than that, with the gutters of the window class.
Flickable {
    id: page
    property bool narrow: false
    default property alias content: col.data
    readonly property int gutter: narrow ? Look.space4 : Look.space6
    readonly property real columnWidth: Math.max(0, Math.min(width - gutter * 2, Look.contentMax))
    readonly property int gap: Look.space4
    // Grids add columns, they do not stretch cards: a card is between `least` and 360 wide.
    function cellWidth(least, available) {
        const w = available === undefined ? columnWidth : available
        const cols = Math.max(1, Math.floor((w + gap) / (least + gap)))
        return Math.floor(Math.min(360, (w - gap * (cols - 1)) / cols))
    }
    contentWidth: width
    contentHeight: col.implicitHeight + gutter + (narrow ? Look.space4 : Look.space5)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded
        contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar } }
    ColumnLayout {
        id: col
        objectName: "pageColumn"
        x: Math.round((page.width - width) / 2)
        y: page.narrow ? Look.space4 : Look.space5
        width: page.columnWidth
        spacing: Look.space5
    }
}
