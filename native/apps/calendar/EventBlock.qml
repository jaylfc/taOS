// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// An event on the hour grid: tinted with its calendar's colour, a bar down the side, time, title, person.
Rectangle {
    id: root
    property var item
    property var grid
    property bool selected: false
    readonly property color tone: Look.hue(item.hue)      // the palette holds strings; tint() needs a colour
    readonly property bool narrow: width < 100
    objectName: "cal.event." + item.seg

    radius: Look.radius10
    color: Look.surface
    activeFocusOnTab: true
    clip: false
    Accessible.role: Accessible.Button
    Accessible.name: item.name
    Accessible.focusable: true
    Accessible.onPressAction: grid.openAsked(item.key, root)

    Keys.onPressed: (event) => {
        const alt = event.modifiers & Qt.AltModifier, shift = event.modifiers & Qt.ShiftModifier
        const k = event.key
        if (alt && shift && (k === Qt.Key_Up || k === Qt.Key_Down))
            grid.engine.resizeBy(item.key, k === Qt.Key_Up ? -0.25 : 0.25)
        else if (alt && (k === Qt.Key_Up || k === Qt.Key_Down))
            grid.engine.moveBy(item.key, 0, k === Qt.Key_Up ? -0.25 : 0.25)
        else if (alt && (k === Qt.Key_Left || k === Qt.Key_Right))
            grid.engine.moveBy(item.key, k === Qt.Key_Left ? -1 : 1, 0)
        else if (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Space)
            grid.openAsked(item.key, root)
        else if (k === Qt.Key_Delete || k === Qt.Key_Backspace)
            grid.engine.remove(item.key)
        else
            return
        event.accepted = true
    }

    Rectangle {
        anchors.fill: parent
        radius: parent.radius
        color: Look.tint(root.tone, root.selected ? 0.30 : hover.hovered ? 0.22 : 0.15)
        border.width: root.selected || root.activeFocus ? 2 : 1
        border.color: root.activeFocus ? Look.focusRing : root.selected ? root.tone : Look.tint(root.tone, 0.35)
    }
    Rectangle {
        x: 2; y: 5
        width: 3
        height: Math.max(0, parent.height - 10)
        radius: 2
        color: root.tone
    }
    Column {
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 10; rightMargin: 4; topMargin: root.height < 40 ? 3 : 6 }
        spacing: 1
        readonly property bool roomy: root.height >= 40
        clip: true
        height: Math.max(0, root.height - (root.height < 40 ? 4 : 9))
        TaosText {
            width: parent.width
            visible: parent.roomy
            text: root.narrow ? root.item.time.split(" - ")[0] : root.item.time
            tabular: true
            elide: Text.ElideRight
            font.pixelSize: Look.caption
            font.weight: Font.DemiBold
            color: Look.textSecondary
        }
        TaosText {
            width: parent.width
            text: root.item.title
            wrapMode: root.height >= (root.narrow ? 56 : 80) ? Text.Wrap : Text.NoWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: Look.small
            font.weight: Font.DemiBold
        }
        TaosText {
            width: parent.width
            visible: root.item.person !== "" && root.height >= 62
            text: root.item.person
            elide: Text.ElideRight
            font.pixelSize: Look.caption
            color: Look.textSecondary
        }
    }

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    MouseArea {
        anchors.fill: parent
        preventStealing: true
        cursorShape: Qt.PointingHandCursor
        onPressed: (mouse) => { root.forceActiveFocus(Qt.MouseFocusReason); root.grid.beginDrag(root, "move", mouse) }
        onPositionChanged: (mouse) => root.grid.moveDrag(root, mouse)
        onReleased: root.grid.endDrag(root)
        onCanceled: root.grid.cancelDrag()
    }
    MouseArea {
        objectName: "cal.resize." + root.item.seg
        visible: !root.item.after
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: Math.min(8, root.height / 3)
        preventStealing: true
        cursorShape: Qt.SizeVerCursor
        onPressed: (mouse) => root.grid.beginDrag(root, "resize", mapToItem(root, mouse.x, mouse.y))
        onPositionChanged: (mouse) => root.grid.moveDrag(root, mapToItem(root, mouse.x, mouse.y))
        onReleased: root.grid.endDrag(root)
        onCanceled: root.grid.cancelDrag()
    }
}
