// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Style 1.0

// The hit area of a small control: put `TouchTarget {}` inside it. In a compact window the control then answers to a
// tap anywhere in at least TaosStyle.minHit by TaosStyle.minHit around its middle; what is drawn does not change. In a wide
// window it is exactly the control's own box. Two parts, both needed: the mask on the control says which points are
// its own, and this item reaching past the control makes Qt offer it points outside its box at all (Qt skips an item
// whose event handling children are all inside it). It takes no button, hover or wheel itself.
MouseArea {
    id: reach
    anchors.fill: parent
    anchors.margins: -TaosStyle.minHit / 2
    acceptedButtons: Qt.NoButton
    property bool upward: true   // false: no reach above the control's own box

    readonly property QtObject mask: QtObject {
        function contains(point : point) : bool {
            const t = reach.parent
            const compact = TaosStyle.isCompact(t.Window.width)
            const dx = compact ? Math.max(0, (TaosStyle.minHit - t.width) / 2) : 0
            const dy = compact ? Math.max(0, (TaosStyle.minHit - t.height) / 2) : 0
            return point.x >= -dx && point.x <= t.width + dx && point.y >= (reach.upward ? -dy : 0) && point.y <= t.height + dy
        }
    }
    Component.onCompleted: parent.containmentMask = mask
}
