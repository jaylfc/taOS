// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0

// The Activity tab: the project's history in plain words, grouped by day, newest first. ActivityEngine asks the
// controller once each time the page comes on screen, then only when the board says that something changed for this project
// (at most once every two seconds). One column: the filters, the list, Load more.
FocusScope {
    id: root
    objectName: "activityTab"
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine: selectCard(id) opens a card; countsChanged says the board moved
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: ask nothing then
    required property var startupArgs
    focus: true
    signal tabRequested(string id)

    readonly property int edge: root.narrow ? Look.space3 : Look.space5
    readonly property bool filtering: engine.filterPerson !== "" || engine.filterKind !== ""

    // a row about a card opens it where cards open: on the board, with its inspector
    function openCard(cardId) {
        root.board.selectCard(cardId)
        root.tabRequested("board")
    }

    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Project activity")

    ActivityEngine {
        id: engine
        objectName: "activityEngine"
        projectId: root.context.projectId
        personId: root.board.currentUserId
        active: root.active
    }
    Connections {
        target: root.board
        // the board heard the project's events: its cards changed, so the activity did too
        function onCountsChanged() {
            if (root.board.selectedProjectId === engine.projectId)
                engine.changed()
        }
    }

    ColumnLayout {
        // a wide window keeps the time beside its row
        anchors { top: parent.top; bottom: parent.bottom; left: parent.left }
        width: Math.min(parent.width, 960)
        spacing: 0

        // Filters: by person and by kind
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: false
            Layout.leftMargin: root.edge
            Layout.rightMargin: root.edge
            Layout.topMargin: Look.space3
            Layout.bottomMargin: Look.space2
            spacing: Look.space3

            TaosText {
                visible: !root.narrow
                text: qsTr("Person")
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
            TaosCombo {
                id: personFilter
                objectName: "personFilter"
                Layout.fillWidth: root.narrow
                Layout.preferredWidth: root.narrow ? -1 : 220
                implicitHeight: root.narrow ? Look.minHit : 32
                model: engine.personModel
                textRole: "name"
                accessibleName: qsTr("Show activity by")
                currentIndex: Math.max(0, engine.personModel.findIndex(p => p.id === engine.filterPerson))
                onActivated: engine.setFilterPerson(engine.personModel[currentIndex].id)
            }
            TaosText {
                visible: !root.narrow
                text: qsTr("Kind")
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
            TaosCombo {
                id: kindFilter
                objectName: "kindFilter"
                Layout.fillWidth: root.narrow
                Layout.preferredWidth: root.narrow ? -1 : 240
                implicitHeight: root.narrow ? Look.minHit : 32
                model: engine.kindModel
                textRole: "word"
                accessibleName: qsTr("Show activity of kind")
                currentIndex: Math.max(0, engine.kindModel.findIndex(k => k.kind === engine.filterKind))
                onActivated: engine.setFilterKind(engine.kindModel[currentIndex].kind)
            }
            Item { Layout.fillWidth: !root.narrow }
        }

        // A refusal while rows are shown: the rows stay, the words say what happened
        StatusBanner {
            objectName: "activityNotice"
            Layout.fillWidth: true
            text: engine.errorText !== "" && !engine.empty ? engine.errorText : ""
            tone: "danger"
            glyph: "alert"
            actionText: qsTr("Try again")
            onAction: engine.fetch()
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // The day-grouped list: a heading per day, then one row per entry.
            ListView {
                id: list
                objectName: "activityList"
                anchors.fill: parent
                visible: !engine.empty
                clip: true
                spacing: Look.space1
                focus: true
                activeFocusOnTab: true
                keyNavigationEnabled: true
                boundsBehavior: Flickable.StopAtBounds
                model: engine.rows
                // a refresh hands the view a new list: keep the place the person scrolled to
                property real keptY: 0
                onContentYChanged: if (!moving && count > 0 && !engine.loading) keptY = contentY
                onMovementEnded: keptY = contentY
                onCountChanged: Qt.callLater(() => { list.contentY = Math.min(list.keptY, Math.max(0, list.contentHeight - list.height)) })
                C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }
                delegate: ActivityRow {
                    required property var modelData
                    width: ListView.view.width
                    entry: modelData
                    board: root.board
                    narrow: root.narrow
                    mid: root.mid
                    edge: root.edge
                    onOpened: (cardId) => root.openCard(cardId)
                }
            }

            // Loading for the first time: the shape of the rows to come
            Column {
                objectName: "activitySkeleton"
                anchors.fill: parent
                anchors.leftMargin: root.edge
                anchors.rightMargin: root.edge
                anchors.topMargin: Look.space3
                spacing: Look.space3
                visible: engine.loading && engine.empty && engine.errorText === ""
                Repeater {
                    model: 6
                    Skeleton { width: parent.width; height: root.narrow ? Look.minHit : 40 }
                }
            }

            EmptyState {
                objectName: "activityEmpty"
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * root.edge, 420)
                visible: !engine.loading && engine.empty && engine.errorText === ""
                glyph: "history"
                title: root.filtering ? qsTr("Nothing matches") : qsTr("No activity yet")
                detail: root.filtering ? qsTr("Nothing here matches these filters. Show everyone and all kinds to see more.")
                                       : qsTr("What happens in this project will show here.")
            }

            // Could not load, and nothing to show: plain words and one clear action
            ColumnLayout {
                objectName: "activityError"
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * root.edge, 420)
                spacing: Look.space3
                visible: !engine.loading && engine.empty && engine.errorText !== ""
                EmptyState {
                    Layout.fillWidth: true
                    glyph: "alert"
                    title: qsTr("Could not load the activity")
                    detail: engine.errorText
                }
                TaosButton {
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("Try again")
                    onClicked: engine.fetch()
                }
            }
        }

        // Load more, under the list
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: false
            Layout.leftMargin: root.edge
            Layout.rightMargin: root.edge
            Layout.topMargin: Look.space2
            Layout.bottomMargin: Look.space3
            visible: engine.more || (engine.limit >= engine.maxLimit && !engine.empty)
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "loadMore"
                visible: engine.more
                enabled: !engine.loading
                implicitHeight: root.narrow ? Look.minHit : implicitHeight
                text: qsTr("Load more")
                Accessible.name: qsTr("Load more activity")
                onClicked: engine.loadMore()
            }
            TaosText {
                visible: !engine.more && engine.limit >= engine.maxLimit
                text: qsTr("Showing the latest %1 entries.").arg(engine.maxLimit)
                font.pixelSize: Look.small
                color: Look.textTertiary
            }
            Item { Layout.fillWidth: true }
        }
    }
}
