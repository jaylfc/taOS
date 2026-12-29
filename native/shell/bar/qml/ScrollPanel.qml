// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The scrolling body of a panel: long lists scroll inside it, and whatever takes the keyboard is brought into view.
Flickable {
    id: f
    contentWidth: width
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    interactive: contentHeight > height
    readonly property Item focused: Window.activeFocusItem
    onFocusedChanged: Qt.callLater(f.reveal)
    function reveal() {
        var i = f.focused
        for (var p = i; p && p !== f.contentItem; p = p.parent) {}
        if (!i || !p) return
        var top = i.mapToItem(f.contentItem, 0, 0).y
        if (top < f.contentY) f.contentY = Math.max(0, top - 4)
        else if (top + i.height > f.contentY + f.height)
            f.contentY = Math.min(Math.max(0, f.contentHeight - f.height), top + i.height - f.height + 4)
    }
}
