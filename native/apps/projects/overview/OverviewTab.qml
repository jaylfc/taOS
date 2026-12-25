// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0
import Taos.Style 1.0
import "../decisions" as Decisions

// The Overview tab: the project header, the four count tiles and the parts that later cards fill in.
// One tree for every width: two columns on a wide window, one column on a phone and in the middle width.
Item {
    id: root
    objectName: "overviewTab"
    required property var context
    required property var board
    required property bool narrow
    required property bool mid
    required property bool active
    required property var startupArgs

    signal tabRequested(string id)

    readonly property bool wide: !root.narrow && !root.mid
    readonly property bool boardReady: root.board !== null && root.board.state === "ready"
    readonly property bool filtered: root.board !== null && root.board.activeFilterCount > 0
    // The page stays once the project has loaded, also when a later refresh fails.
    readonly property bool loaded: engine.name !== "" && elementsEngine.state !== "error" && elementsEngine.state !== "refused"
    readonly property int sideMargin: root.narrow ? Look.space4 : Look.space5

    // The right column takes room only once one of its parts is ready.
    readonly property bool sideReady: root.partReady(peopleLoader) || root.partReady(recentLoader) || root.partReady(elementLoader)
    readonly property bool twoColumns: root.wide && root.sideReady

    property var members: engine.members

    function partReady(loader) {
        return loader.item !== null && loader.item.ready === true
    }

    OverviewEngine {
        id: engine
        objectName: "overviewEngine"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
    }

    ElementsEngine {
        id: elementsEngine
        objectName: "elementsEngine"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
    }

    Decisions.TabInfo {
        id: decisionsInfo
    }

    function openWaiting() {
        root.tabRequested(decisionsInfo.ready ? "decisions" : "board")
    }

    function lastUpdatedText() {
        if (engine.lastUpdated <= 0)
            return qsTr("Could not refresh. Showing what was loaded before.")
        var d = new Date(engine.lastUpdated * 1000)
        return qsTr("Last updated %1. Could not refresh.").arg(Qt.formatTime(d, "hh:mm"))
    }

    C.ScrollView {
        id: scroll
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true
        visible: root.loaded

        GridLayout {
            id: grid
            objectName: "overviewGrid"
            width: Math.min(scroll.availableWidth, 1440)     // very wide windows keep a readable page
            columns: root.wide ? 2 : 1
            columnSpacing: Look.space5
            rowSpacing: Look.space4

            // Left column: header, stale and error lines, tiles
            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                Layout.leftMargin: root.sideMargin
                Layout.rightMargin: root.twoColumns ? 0 : root.sideMargin
                Layout.topMargin: Look.space5
                spacing: Look.space4
                visible: root.loaded

                ProjectHeader {
                    Layout.fillWidth: true
                    overview: engine
                    members: root.members
                }

                TaosText {
                    objectName: "overviewStale"
                    visible: root.loaded && root.failed
                    text: root.lastUpdatedText()
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }

                TaosText {
                    objectName: "overviewCountsError"
                    visible: engine.countsError !== ""
                    text: engine.countsError
                    color: Look.warning
                    font.pixelSize: Look.small
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }

                GridLayout {
                    id: tiles
                    objectName: "overviewTiles"
                    Layout.fillWidth: true
                    Layout.topMargin: Look.space2
                    columns: root.wide ? 4 : 2
                    columnSpacing: Look.space3
                    rowSpacing: Look.space3

                    StatTile {
                        Layout.fillWidth: true
                        tileId: "ready"
                        label: qsTr("Ready")
                        glyph: "grid"
                        known: root.boardReady
                        value: root.board ? root.board.readyCount : 0
                        announce: qsTr("Ready")
                        onActivated: root.tabRequested("board")
                    }
                    StatTile {
                        Layout.fillWidth: true
                        tileId: "progress"
                        label: qsTr("In progress")
                        glyph: "clock"
                        known: root.boardReady
                        value: root.board ? root.board.progressCount : 0
                        announce: qsTr("In progress")
                        onActivated: root.tabRequested("board")
                    }
                    StatTile {
                        Layout.fillWidth: true
                        tileId: "done"
                        label: qsTr("Done")
                        glyph: "check-circle"
                        known: root.boardReady
                        value: root.board ? root.board.doneCount : 0
                        announce: qsTr("Done")
                        onActivated: root.tabRequested("board")
                    }
                    StatTile {
                        Layout.fillWidth: true
                        tileId: "waiting"
                        label: qsTr("Waiting for you")
                        glyph: "bell"
                        known: engine.waitingKnown
                        value: engine.waitingCount
                        announce: qsTr("Waiting for you")
                        onActivated: root.openWaiting()
                    }
                }

                TaosText {
                    objectName: "overviewFiltered"
                    visible: root.filtered
                    text: qsTr("The board is filtered, so these numbers are too.")
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }

            // Right column on a wide window, below the tiles otherwise: the parts later cards fill in
            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                Layout.leftMargin: root.wide ? 0 : root.sideMargin
                Layout.rightMargin: root.sideMargin
                Layout.topMargin: root.wide ? Look.space5 : 0
                spacing: Look.space4
                visible: root.loaded && root.sideReady

                Loader {
                    id: peopleLoader
                    Layout.fillWidth: true
                    active: root.active
                    source: Qt.resolvedUrl("PeopleCard.qml")
                    onLoaded: {
                        if (item) {
                            item.context = root.context
                            item.visible = item.ready === true
                        }
                    }
                }
                Loader {
                    id: recentLoader
                    Layout.fillWidth: true
                    active: root.active
                    source: Qt.resolvedUrl("RecentCard.qml")
                    onLoaded: {
                        if (item) {
                            item.context = root.context
                            item.visible = item.ready === true
                        }
                    }
                }
                Loader {
                    id: elementLoader
                    Layout.fillWidth: true
                    active: root.active
                    source: Qt.resolvedUrl("ElementGrid.qml")
                    onLoaded: {
                        if (item) {
                            item.context = root.context
                            item.visible = item.ready === true
                        }
                    }
                }
            }
        }
    }

    // Loading: placeholders in the shape of the header and the tiles, only while nothing is loaded yet
    ColumnLayout {
        id: skeleton
        objectName: "overviewSkeleton"
        visible: !root.loaded && engine.state === "loading"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: root.sideMargin
        anchors.rightMargin: root.sideMargin
        anchors.topMargin: Look.space5
        spacing: Look.space3
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Loading overview")

        Skeleton { Layout.preferredWidth: 220; Layout.preferredHeight: 26 }
        Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 16; Layout.maximumWidth: 420 }
        GridLayout {
            Layout.fillWidth: true
            Layout.topMargin: Look.space3
            columns: root.wide ? 4 : 2
            columnSpacing: Look.space3
            rowSpacing: Look.space3
            Repeater {
                model: 4
                Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 92 }
            }
        }
    }

    // Nothing loaded and the project could not be read
    ColumnLayout {
        id: errorBox
        objectName: "overviewError"
        visible: !root.loaded && root.failed
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * root.sideMargin, 420)
        spacing: Look.space4

        EmptyState {
            Layout.fillWidth: true
            glyph: engine.state === "refused" ? "lock" : "alert"
            title: engine.state === "refused" ? qsTr("This project is not available") : qsTr("Could not load this project")
            detail: engine.state === "refused" ? qsTr("You do not have access to this project, or it no longer exists.")
                                               : qsTr("Check the connection to your home device and try again.")
        }
        TaosButton {
            objectName: "overviewRetry"
            visible: engine.state === "error"
            text: qsTr("Try again")
            Layout.alignment: Qt.AlignHCenter
            Layout.minimumHeight: root.narrow ? 44 : 0
            onClicked: engine.refresh()
            accessibleName: qsTr("Try again")
        }
    }
}