// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Dock

// Customise the dock, on the dock itself: every section gets a dashed outline and a minus, dragging one moves it and
// the others make room. One pointer area serves all of it, so nothing under the pointer is made again mid-drag.
// Fills the strip; the badges and a lifted section stand in the room above it (Layout.minBand).
Item {
    id: edit
    property string pressedId: ""
    property bool dragging: false
    property real grab: 0             // pointer minus the section's start, along the strip
    property real pointer: 0
    property point pressedAt
    readonly property var sections: Dock.editSections
    // how far the dragged section stands from the place it has in the row, and how far it is lifted off it
    readonly property real shift: {
        var s = dragging ? section(pressedId) : null
        return s ? pointer - grab - (Dock.vertical ? s.y : s.x) : 0
    }
    readonly property int lift: 14
    readonly property int badge: Math.max(16, Math.min(22, Math.round(Dock.iconSize * 0.7)))

    function section(id) {
        var l = sections
        for (var i = 0; i < l.length; ++i) if (l[i].id === id) return l[i]
        return null
    }
    function offsetX(id) { return !dragging || id !== pressedId ? 0 : Dock.vertical ? (Dock.position === "left" ? lift : -lift) : shift }
    function offsetY(id) { return !dragging || id !== pressedId ? 0 : Dock.vertical ? shift : -lift }
    // on the corner away from the screen edge, so that an attached dock never cuts it off
    function badgeX(width) { return Dock.position === "right" ? -badge * 0.3 : width - badge * 0.7 }
    function badgeRect(s) { return Qt.rect(s.x + badgeX(s.width), s.y - badge * 0.4, badge, badge) }
    function hit(p, r) { return p.x >= r.x && p.x < r.x + r.width && p.y >= r.y && p.y < r.y + r.height }
    // a neighbour's minus would be drawn over the section in the hand
    function covered(s) {
        var d = dragging && s.id !== pressedId ? section(pressedId) : null
        if (!d) return false
        var r = badgeRect(s), x = d.x + offsetX(d.id), y = d.y + offsetY(d.id)
        return r.x < x + d.width && r.x + r.width > x && r.y < y + d.height && r.y + r.height > y
    }
    function badgeAt(p) {
        var l = sections
        for (var i = 0; i < l.length; ++i) if (l[i].removable && hit(p, badgeRect(l[i]))) return l[i].id
        return ""
    }
    function sectionAt(p) {
        var l = sections
        for (var i = 0; i < l.length; ++i) if (hit(p, l[i])) return l[i]
        return null
    }

    MouseArea {
        id: area
        objectName: "dockEditArea"
        anchors.fill: parent
        anchors.margins: -12
        cursorShape: edit.dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        property string minus: ""
        Accessible.ignored: true
        function local(m) { return Qt.point(m.x - 12, m.y - 12) }
        onPressed: (m) => {
            var p = local(m)
            edit.pressedAt = p
            minus = edit.badgeAt(p)
            var s = minus === "" ? edit.sectionAt(p) : null
            edit.pressedId = s && m.button === Qt.LeftButton ? s.id : ""
            if (s) edit.grab = Dock.vertical ? p.y - s.y : p.x - s.x
        }
        onPositionChanged: (m) => {
            if (edit.pressedId === "") return
            var p = local(m)
            if (!edit.dragging && Math.abs(Dock.vertical ? p.y - edit.pressedAt.y : p.x - edit.pressedAt.x) < 8) return
            edit.pointer = Dock.vertical ? p.y : p.x
            edit.dragging = true
            var s = edit.section(edit.pressedId)
            if (s) Dock.editDragAt(edit.pressedId, edit.pointer - edit.grab + (Dock.vertical ? s.height : s.width) / 2)
        }
        onReleased: (m) => {
            if (edit.dragging) Dock.editDrop()
            else if (minus !== "" && edit.badgeAt(local(m)) === minus) Dock.editRemove(minus)
            edit.dragging = false
            edit.pressedId = ""
        }
        onCanceled: { Dock.editCancel(); edit.dragging = false; edit.pressedId = "" }
    }

    Repeater {
        model: edit.sections
        delegate: Item {
            id: mark
            required property var modelData
            readonly property bool focused: Dock.editFocus === modelData.id
            objectName: "dock-section:" + modelData.id
            x: modelData.x + edit.offsetX(modelData.id); y: modelData.y + edit.offsetY(modelData.id)
            width: modelData.width; height: modelData.height
            Accessible.role: Accessible.Grouping
            Accessible.name: qsTr("%1 section").arg(modelData.label)
            Accessible.focused: focused
            Shape {
                anchors.fill: parent
                anchors.margins: -3
                antialiasing: true
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: mark.focused ? Theme.focusRing : Theme.accent
                    strokeWidth: mark.focused ? 2 : 1
                    strokeStyle: mark.focused || (edit.dragging && edit.pressedId === mark.modelData.id) ? ShapePath.SolidLine : ShapePath.DashLine
                    dashPattern: [4, 3]
                    fillColor: "transparent"
                    PathRectangle { width: mark.width + 6; height: mark.height + 6; radius: Math.round((Dock.radius + 3) * Theme.radiusScale) }
                }
            }
            Rectangle {
                objectName: "dock-section-remove:" + mark.modelData.id
                visible: mark.modelData.removable && !edit.covered(mark.modelData)
                x: edit.badgeX(mark.width)
                y: -edit.badge * 0.4
                width: edit.badge; height: edit.badge; radius: edit.badge / 2
                color: Theme.text
                Rectangle { anchors.centerIn: parent; width: Math.round(parent.width / 2); height: 2; radius: 1; color: Theme.ground }
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Remove %1 from the dock").arg(mark.modelData.label)
                Accessible.onPressAction: Dock.editRemove(mark.modelData.id)
            }
        }
    }
}
