// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The Kanban view: Ready, In progress and Done side by side, each scrolling on its own, with the "needs
// attention" strip underneath. Counts in the headers are the true totals.
Item {
    id: root
    required property var engine
    property string cursorId: ""
    property string dropColumn: ""
    property bool loading: false
    signal menuAt(string id, var item)
    signal dragBegin(string id, point scenePos)
    signal dragMove(point scenePos)
    signal dragEnd(point scenePos)
    signal cursorTo(string id)
    signal trayRequested()
    objectName: "board"

    property bool hideFinished: root.engine.hideFinished

    function columnAt(scenePoint) {
        for (let i = 0; i < columns.length; ++i) {
            const p = columns[i].mapFromItem(null, scenePoint.x, scenePoint.y)
            if (p.x >= 0 && p.x <= columns[i].width && p.y >= 0 && p.y <= columns[i].height)
                return columns[i].columnId
        }
        return ""
    }
    function reveal(id) {
        for (const c of columns) {
            const i = c.model.indexOfId(id)
            if (i >= 0) c.view.positionViewAtIndex(i, ListView.Contain)
        }
    }
    onCursorIdChanged: {
        reveal(cursorId)
        root.engine.setCursorCard(cursorId)
    }
    Connections {
        target: root.engine
        function onCursorMoved(from, to) { if (root.cursorId === from) root.cursorTo(to) }
    }

    component Col: BoardColumn {
        property string columnId: ""
        property var cardModel: null
        model: cardModel
        loading: root.loading
        dropActive: root.dropColumn === columnId
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumWidth: 220
        Layout.preferredWidth: 1
        objectName: "column-" + columnId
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

    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        RowLayout {
            id: columnsRow
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.topMargin: 6
            spacing: 12
            Col { id: ready; columnId: "ready"; title: qsTr("Ready"); count: root.engine.readyCount; cardModel: root.engine.readyModel
                  emptyText: root.engine.activeFilterCount > 0 ? qsTr("No cards match") : qsTr("Nothing waiting") }
            Col { id: progress; columnId: "inprogress"; title: qsTr("In progress"); count: root.engine.progressCount; cardModel: root.engine.progressModel
                  emptyText: root.engine.activeFilterCount > 0 ? qsTr("No cards match") : qsTr("Nobody is working on anything") }
            Col { id: done; columnId: "done"; title: qsTr("Done"); count: root.engine.doneCount; cardModel: root.engine.doneModel
                  emptyText: root.engine.activeFilterCount > 0 ? qsTr("No cards match") : qsTr("Nothing finished yet")
                  moreText: root.engine.doneShown < root.engine.doneCount ? qsTr("Show %1 more").arg(Math.min(50, root.engine.doneCount - root.engine.doneShown)) : ""
                  onMoreRequested: root.engine.loadMoreDone()
                  visible: !root.hideFinished }
        }
        AttentionStrip {
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.bottomMargin: 10
            engine: root.engine
            onClicked: root.trayRequested()
        }
    }

    readonly property var columns: root.hideFinished ? [ready, progress] : [ready, progress, done]
}
