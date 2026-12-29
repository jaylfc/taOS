// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// Day and week: the day heads, the all-day bars and the hour grid with the events on it. Dragging an
// event moves it, its lower edge resizes it, both in quarter hours; Escape drops the drag.
Item {
    id: root
    required property var engine
    property string openKey: ""
    signal openAsked(string key, Item item)
    signal newAsked(string date, real row)
    signal dismissAsked()

    readonly property int gutter: 64
    readonly property int count: daysRep.count
    readonly property real columnWidth: count > 0 ? Math.floor((width - gutter - Look.space2) / count) : 0
    readonly property real rowHeight: Math.max(52, Math.floor(flick.height / 10))
    property var drag: null          // {key, mode, column, top, length, x, y, days, rows, moved, hue, title}
    readonly property bool dragging: drag !== null
    property string placedFor: ""

    function cancelDrag() { drag = null }
    function blockFor(key) {
        for (let i = 0; i < blocksRep.count; i++) {
            const b = blocksRep.itemAt(i)
            if (b && b.objectName === "cal.event." + key)
                return b
        }
        return null
    }
    function snap(rows) { return Math.round(rows * 4) / 4 }
    function beginDrag(block, mode, at) {
        const p = block.mapToItem(rows, at.x, at.y)
        drag = { key: block.item.key, mode: mode, column: block.item.column, top: block.item.top,
                 length: block.item.length, x: p.x, y: p.y, days: 0, rows: 0, moved: false,
                 hue: block.item.hue, title: block.item.title }
    }
    function moveDrag(block, at) {
        if (!drag)
            return
        const p = block.mapToItem(rows, at.x, at.y)
        const dx = p.x - drag.x, dy = p.y - drag.y
        if (!drag.moved && Math.abs(dx) < 6 && Math.abs(dy) < 6)
            return
        const next = Object.assign({}, drag)
        next.moved = true
        next.days = drag.mode === "resize" ? 0
                  : Math.max(-drag.column, Math.min(count - 1 - drag.column, Math.round(dx / columnWidth)))
        if (drag.mode === "resize")
            next.rows = snap(drag.top + drag.length + dy / rowHeight) - (drag.top + drag.length)
        else
            next.rows = Math.abs(dy) < rowHeight / 8 ? 0 : snap(drag.top + dy / rowHeight) - drag.top
        drag = next
    }
    function endDrag(block) {
        const d = drag
        drag = null
        if (!d)
            return
        if (!d.moved)
            openAsked(d.key, block)
        else if (d.mode === "resize")
            engine.resizeBy(d.key, d.rows)
        else
            engine.moveBy(d.key, d.days, d.rows)
    }
    // Show the morning (or the first event) once per range; a refetch never moves the place.
    function place() {
        const key = engine.view + "|" + (count > 0 ? daysRep.itemAt(0).item.date : "")
        if (key === placedFor || flick.height <= 0 || !engine.loaded || count === 0)
            return
        placedFor = key
        flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height, engine.firstRow * rowHeight - 8))
    }
    Connections {
        target: root.engine
        function onChanged() { Qt.callLater(root.place) }
        function onStatusChanged() { Qt.callLater(root.place) }
    }
    onVisibleChanged: Qt.callLater(place)
    onHeightChanged: Qt.callLater(place)

    // day heads
    Item {
        id: heads
        width: parent.width
        height: 56
        Row {
            x: root.gutter
            height: parent.height
            Repeater {
                id: daysRep
                model: root.engine.days
                delegate: Item {
                    id: head
                    required property var item
                    objectName: "cal.head." + item.date
                    width: root.columnWidth
                    height: heads.height
                    Accessible.role: Accessible.ColumnHeader
                    Accessible.name: item.name
                    Column {
                        anchors.centerIn: parent
                        spacing: 2
                        TaosText {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: head.item.weekday
                            font.pixelSize: Look.caption
                            font.weight: Font.DemiBold
                            color: head.item.today ? Look.accent : Look.textSecondary
                        }
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 28; height: 28; radius: 14
                            color: head.item.today ? Look.accent : head.item.selected ? Look.selection : "transparent"
                            border.width: head.item.next ? 1 : 0
                            border.color: Look.textSecondary
                            TaosText {
                                anchors.centerIn: parent
                                text: head.item.number
                                tabular: true
                                font.weight: Font.DemiBold
                                color: head.item.today ? Look.accentText : Look.text
                            }
                        }
                    }
                    TapHandler { onTapped: root.engine.selected = head.item.date }
                }
            }
        }
    }

    // all-day bars
    Item {
        id: allDay
        anchors.top: heads.bottom
        width: parent.width
        readonly property int lanes: root.engine.allDayLanes
        height: lanes > 0 ? lanes * 26 + Look.space1 : 0
        TaosText {
            visible: allDay.lanes > 0
            x: Look.space3; y: 5
            text: qsTr("all day")
            font.pixelSize: Look.caption
            color: Look.textSecondary
        }
        Repeater {
            model: root.engine.bars
            delegate: EventChip {
                required property var item
                objectName: "cal.allday." + item.key
                x: root.gutter + item.column * root.columnWidth + 2
                y: item.lane * 26
                width: item.span * root.columnWidth - 4
                height: 24
                event: item
                filled: true
                selected: root.openKey === item.key
                onClicked: root.openAsked(item.key, this)
            }
        }
    }
    Rectangle { anchors.top: allDay.bottom; width: parent.width; height: 1; color: Look.hairline }

    Flickable {
        id: flick
        objectName: "cal.grid"
        property alias rowHeight: root.rowHeight
        property alias columnWidth: root.columnWidth
        anchors { left: parent.left; right: parent.right; top: allDay.bottom; topMargin: 1; bottom: parent.bottom }
        contentHeight: rows.height + Look.space2
        boundsBehavior: Flickable.StopAtBounds
        interactive: !root.dragging
        clip: true
        C.ScrollBar.vertical: TaosScrollBar {}

        Item {
            id: rows
            objectName: "cal.rows"
            width: flick.width
            height: root.engine.hourLabels.length * root.rowHeight

            Repeater {
                model: root.engine.hourLabels
                delegate: Item {
                    required property string modelData
                    required property int index
                    y: index * root.rowHeight
                    width: rows.width
                    Rectangle { x: root.gutter; width: root.count * root.columnWidth; height: 1; color: Look.hairline }
                    TaosText {
                        width: root.gutter - Look.space2
                        y: parent.index === 0 ? 2 : -7
                        horizontalAlignment: Text.AlignRight
                        text: parent.modelData
                        tabular: true
                        font.pixelSize: Look.caption
                        color: Look.textSecondary
                    }
                }
            }
            Repeater {
                model: root.engine.days
                delegate: Item {
                    id: column
                    required property var item
                    required property int index
                    x: root.gutter + index * root.columnWidth
                    width: root.columnWidth
                    height: rows.height
                    Rectangle { anchors.fill: parent; color: Look.text; opacity: 0.025; visible: (column.item.next || column.item.selected && !column.item.today) && root.count > 1 }
                    Rectangle { width: 1; height: parent.height; color: Look.hairline }
                    // an hour that this day does not have: the clocks go forward or back
                    Repeater {
                        model: column.item.missing
                        delegate: Rectangle {
                            required property int modelData
                            y: modelData * root.rowHeight + 1
                            width: column.width
                            height: root.rowHeight - 1
                            color: Look.disabledFill
                            Accessible.role: Accessible.StaticText
                            Accessible.name: qsTr("The clocks change: this hour does not exist on %1").arg(column.item.name)
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.dismissAsked()
                        onDoubleClicked: (mouse) => root.newAsked(column.item.date, Math.floor(mouse.y / root.rowHeight * 2) / 2)
                    }
                }
            }
            Repeater {
                id: blocksRep
                model: root.engine.blocks
                delegate: EventBlock {
                    required property var model
                    item: model.item
                    grid: root
                    x: root.gutter + item.column * root.columnWidth + 2 + item.lane * width + item.lane * 2
                    y: item.top * root.rowHeight + 1
                    width: (root.columnWidth - 5 - 2 * (item.lanes - 1)) / item.lanes
                    height: Math.max(24, item.length * root.rowHeight - 2)
                    selected: root.openKey === item.key
                    opacity: root.drag && root.drag.moved && root.drag.key === item.key ? 0.4 : 1
                }
            }
            Rectangle {
                id: ghost
                objectName: "cal.ghost"
                visible: root.drag !== null && root.drag.moved
                readonly property bool resize: visible && root.drag.mode === "resize"
                x: visible ? root.gutter + (root.drag.column + root.drag.days) * root.columnWidth + 2 : 0
                y: visible ? (root.drag.top + (resize ? 0 : root.drag.rows)) * root.rowHeight + 1 : 0
                width: root.columnWidth - 5
                height: visible ? Math.max(0.25, root.drag.length + (resize ? root.drag.rows : 0)) * root.rowHeight - 2 : 0
                radius: Look.radius10
                readonly property color tone: Look.hue(visible ? root.drag.hue : "grey")
                color: Look.tint(tone, 0.22)
                border.width: 2
                border.color: Look.focusRing
                z: 5
                TaosText {
                    anchors { fill: parent; margins: Look.space2 }
                    text: ghost.visible ? root.drag.title : ""
                    elide: Text.ElideRight
                    font.pixelSize: Look.small
                    font.weight: Font.DemiBold
                }
            }
            // now
            Item {
                objectName: "cal.now"
                visible: root.engine.nowColumn >= 0
                y: root.engine.nowRow * root.rowHeight
                z: 6
                Rectangle {
                    x: root.gutter + root.engine.nowColumn * root.columnWidth
                    y: -1
                    width: root.columnWidth
                    height: 2
                    color: Look.danger
                }
                Rectangle {
                    x: root.gutter + root.engine.nowColumn * root.columnWidth - 4
                    y: -4
                    width: 8; height: 8; radius: 4
                    color: Look.danger
                }
            }
        }
    }
}
