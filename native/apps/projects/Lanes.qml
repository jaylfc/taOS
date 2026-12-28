// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The Lanes view: one horizontal lane per group (assignee, parent, label or priority), the same three columns
// inside each. A lane folds shut from its header. Cards move between the columns of a lane the way they do on
// the Kanban view.
Item {
    id: root
    required property var engine
    property string cursorId: ""
    property string dropColumn: ""
    signal menuAt(string id, var item)
    signal dragBegin(string id, point scenePos)
    signal dragMove(point scenePos)
    signal dragEnd(point scenePos)
    signal cursorTo(string id)
    objectName: "lanes"

    property bool hideFinished: root.engine.hideFinished
    function columnAt(scenePoint) {
        const p = headerRow.mapFromItem(null, scenePoint.x, scenePoint.y)
        if (p.x < 0 || p.x > headerRow.width || p.y < -4000 || p.y > 4000) return ""
        const cols = hideFinished ? ["ready", "inprogress"] : ["ready", "inprogress", "done"]
        const w = headerRow.width / cols.length
        return cols[Math.max(0, Math.min(cols.length - 1, Math.floor(p.x / w)))]
    }
    function reveal(id) {}

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 14
        spacing: 8
        RowLayout {
            id: headerRow
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 12
            Repeater {
                model: hideFinished
                    ? [{t: qsTr("Ready"), c: root.engine.readyCount, id: "ready"}, {t: qsTr("In progress"), c: root.engine.progressCount, id: "inprogress"}]
                    : [{t: qsTr("Ready"), c: root.engine.readyCount, id: "ready"}, {t: qsTr("In progress"), c: root.engine.progressCount, id: "inprogress"},
                       {t: qsTr("Done"), c: root.engine.doneCount, id: "done"}]
                delegate: Rectangle {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: 30
                    radius: 8
                    color: root.dropColumn === modelData.id ? Look.tint(Look.accent, 0.14) : "transparent"
                    RowLayout {
                        anchors { fill: parent; leftMargin: 6 }
                        spacing: 8
                        TaosText { text: modelData.t; font.weight: Font.DemiBold; font.pixelSize: Look.bodyMedium
                                   Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
                        TaosText { text: modelData.c.toLocaleString(Qt.locale(), "f", 0); color: Look.textSecondary; font.pixelSize: Look.small
                                   font.features: { "tnum": 1 } }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }
        ListView {
            id: laneList
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 12
            model: root.engine.lanes
            boundsBehavior: Flickable.StopAtBounds
            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded }
            delegate: Item {
                id: lane
                required property string laneKey
                required property string title
                required property string subtitle
                required property int count
                required property var ready
                required property var progress
                required property var done
                required property int doneTotal
                required property int index
                property bool open: true
                width: laneList.width
                height: laneHead.height + (open ? Math.min(460, Math.max(ready.count, progress.count, done.count, 1) * 96 + 24) + 8 : 0)
                Behavior on height { NumberAnimation { duration: Look.base; easing.type: Look.ease } }
                clip: true
                Accessible.role: Accessible.Grouping
                Accessible.name: qsTr("Lane %1, %n card(s)", "", count).arg(title)
                C.AbstractButton {
                    id: laneHead
                    width: parent.width
                    height: 36
                    hoverEnabled: true
                    Accessible.role: Accessible.Button
                    Accessible.name: (lane.open ? qsTr("Fold lane %1") : qsTr("Open lane %1")).arg(lane.title)
                    onClicked: lane.open = !lane.open
                    background: Rectangle { radius: 8; color: laneHead.hovered ? Look.hover : Look.field; border.width: 1; border.color: Look.hairline }
                    contentItem: RowLayout {
                        spacing: 8
                        Glyph { Layout.leftMargin: 10; name: lane.open ? "chevron-down" : "chevron-right"; size: 14; stroke: 2; color: Look.textSecondary }
                        Avatar { visible: root.engine.groupBy === "assignee" && lane.laneKey !== ""; name: lane.laneKey
                                 person: lane.laneKey === root.engine.currentUserId; size: 22 }
                        TaosText { text: lane.title; font.weight: Font.DemiBold; font.pixelSize: Look.bodyMedium; elide: Text.ElideRight
                                   Layout.maximumWidth: 360 }
                        TaosText { text: lane.count; color: Look.textSecondary; font.pixelSize: Look.small; font.features: { "tnum": 1 } }
                        Item { Layout.fillWidth: true }
                    }
                }
                RowLayout {
                    visible: lane.open
                    anchors { top: laneHead.bottom; topMargin: 8; left: parent.left; right: parent.right; bottom: parent.bottom }
                    spacing: 12
                    Repeater {
                        model: hideFinished ? [lane.ready, lane.progress] : [lane.ready, lane.progress, lane.done]
                        delegate: BoardColumn {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 1
                            inLane: true
                            model: modelData
                            count: modelData ? modelData.count : 0
                            dropActive: root.dropColumn === (hideFinished ? ["ready", "inprogress"] : ["ready", "inprogress", "done"])[index]
                            emptyText: ""
                            delegate: BoardTile {
                                width: ListView.view ? ListView.view.width : 240
                                engine: root.engine
                                cursorId: root.cursorId
                                onMenuAt: (id, item) => root.menuAt(id, item)
                                onDragBegin: (id, p) => root.dragBegin(id, p)
                                onDragMove: (p) => root.dragMove(p)
                                onDragEnd: (p) => root.dragEnd(p)
                                onCursorTo: (id) => root.cursorTo(id)
                            }
                        }
                    }
                }
            }
        }
    }
}
