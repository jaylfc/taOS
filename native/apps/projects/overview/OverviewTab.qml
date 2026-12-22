// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0
import Taos.Projects 1.0
import Taos.Style 1.0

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

    property var members: overview.members

    OverviewEngine {
        id: overview
        objectName: "overviewEngine"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
    }

    function refreshMembers() {
        // members are loaded by the engine; this is a no-op hook kept for the refresh flow
    }

    Connections {
        target: root.context
        function onProjectChanged() { /* engine follows projectId */ }
    }

    C.ScrollView {
        id: scroll
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            width: scroll.availableWidth
            spacing: Look.space4

            Item { Layout.preferredHeight: Look.space4; Layout.fillWidth: true }

            // ------- Desktop two-column layout (when mid/wide) -------
            RowLayout {
                id: desktopRow
                visible: !root.narrow && root.mid
                spacing: Look.space8

                // Left column: header, tiles, stats, empty state, retry button
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: Look.space5
                    Layout.rightMargin: Look.space5
                    spacing: Look.space4

                    ProjectHeader {
                        Layout.fillWidth: true
                        overview: overview
                        members: root.members
                    }

                    TaosText {
                        objectName: "overviewCountsError"
                        visible: overview.countsError !== ""
                        text: overview.countsError !== "" ? qsTr("Some counts could not be loaded: %1").arg(overview.countsError) : ""
                        color: Look.warning
                        font.pixelSize: Look.small
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }

                    TaosText {
                        objectName: "overviewStale"
                        visible: overview.lastUpdated > 0 && overview.countsError !== ""
                        text: {
                            if (overview.lastUpdated <= 0)
                                return ""
                            var d = new Date(overview.lastUpdated * 1000)
                            return qsTr("Last updated %1").arg(Qt.formatTime(d, "hh:mm"))
                        }
                        color: Look.textSecondary
                        font.pixelSize: Look.small
                        Layout.fillWidth: true
                    }

                    GridLayout {
                        id: tiles
                        objectName: "overviewTiles"
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: Look.space4
                        rowSpacing: Look.space4

                        StatTile {
                            Layout.fillWidth: true
                            tileId: "ready"
                            label: qsTr("Ready")
                            glyph: "grid"
                            known: overview.state !== "loading"
                            value: root.board ? root.board.readyCount : 0
                            announce: qsTr("Ready")
                            onActivated: root.tabRequested("board")
                        }
                        StatTile {
                            Layout.fillWidth: true
                            tileId: "progress"
                            label: qsTr("In progress")
                            glyph: "clock"
                            known: overview.state !== "loading"
                            value: root.board ? root.board.progressCount : 0
                            announce: qsTr("In progress")
                            onActivated: root.tabRequested("board")
                        }
                        StatTile {
                            Layout.fillWidth: true
                            tileId: "done"
                            label: qsTr("Done")
                            glyph: "check-circle"
                            known: overview.state !== "loading"
                            value: root.board ? root.board.doneCount : 0
                            announce: qsTr("Done")
                            onActivated: root.tabRequested("board")
                        }
                        StatTile {
                            Layout.fillWidth: true
                            tileId: "waiting"
                            label: qsTr("Waiting for you")
                            glyph: "bell"
                            known: overview.waitingKnown
                            value: overview.waitingCount
                            announce: qsTr("Waiting for you")
                            onActivated: root.waitingKnown ? root.tabRequested("decisions") : root.tabRequested("board")
                        }
                    }

                    Loader {
                        id: peopleLoader
                        Layout.fillWidth: true
                        active: root.active
                        source: Qt.resolvedUrl("PeopleCard.qml")
                        onLoaded: {
                            if (item) {
                                item.context = root.context
                                item.visible = item.ready === true
                                item.height = item.ready === true ? undefined : 0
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

                    EmptyState {
                        Layout.fillWidth: true
                        visible: overview.state === "refused" || overview.state === "error"
                        glyph: overview.state === "refused" ? "lock" : "alert-circle"
                        title: overview.state === "refused" ? qsTr("This project is not available") : qsTr("Could not load this project")
                        detail: overview.errorText
                    }

                    TaosButton {
                        objectName: "overviewRetry"
                        visible: overview.state === "error"
                        text: qsTr("Try again")
                        Layout.alignment: Qt.AlignHCenter
                        onClicked: overview.refresh()
                        accessibleName: qsTr("Try again")
                    }

                    Item { Layout.preferredHeight: Look.space5; Layout.fillWidth: true }
                }

                // Right column: card loaders (people, recent, elements)
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Look.space4

                    Loader {
                        id: peopleLoader
                        Layout.fillWidth: true
                        active: root.active
                        source: Qt.resolvedUrl("PeopleCard.qml")
                        onLoaded: {
                            if (item) {
                                item.context = root.context
                                item.visible = item.ready === true
                                item.height = item.ready === true ? undefined : 0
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

            // ------- Phone one-column layout (when narrow) -------
            // When narrow, the desktop RowLayout is hidden above, and the
            // existing content below is laid out in a single column.
            ColumnLayout {
                Layout.fillWidth: true
                Layout.leftMargin: Look.space5
                Layout.rightMargin: Look.space5
                spacing: Look.space4

                ProjectHeader {
                    Layout.fillWidth: true
                    overview: overview
                    members: root.members
                }

                TaosText {
                    objectName: "overviewCountsError"
                    visible: overview.countsError !== ""
                    text: overview.countsError !== "" ? qsTr("Some counts could not be loaded: %1").arg(overview.countsError) : ""
                    color: Look.warning
                    font.pixelSize: Look.small
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }

                TaosText {
                    objectName: "overviewStale"
                    visible: overview.lastUpdated > 0 && overview.countsError !== ""
                    text: {
                        if (overview.lastUpdated <= 0)
                            return ""
                        var d = new Date(overview.lastUpdated * 1000)
                        return qsTr("Last updated %1").arg(Qt.formatTime(d, "hh:mm"))
                    }
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    Layout.fillWidth: true
                }

                GridLayout {
                    id: tiles
                    objectName: "overviewTiles"
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Look.space4
                    rowSpacing: Look.space4

                    StatTile {
                        Layout.fillWidth: true
                        tileId: "ready"
                        label: qsTr("Ready")
                        glyph: "grid"
                        known: true
                        value: root.board ? root.board.readyCount : 0
                        announce: qsTr("Ready")
                        onActivated: root.tabRequested("board")
                    }
                    StatTile {
                        Layout.fillWidth: true
                        tileId: "progress"
                        label: qsTr("In progress")
                        glyph: "clock"
                        known: true
                        value: root.board ? root.board.progressCount : 0
                        announce: qsTr("In progress")
                        onActivated: root.tabRequested("board")
                    }
                    StatTile {
                        Layout.fillWidth: true
                        tileId: "done"
                        label: qsTr("Done")
                        glyph: "check-circle"
                        known: true
                        value: root.board ? root.board.doneCount : 0
                        announce: qsTr("Done")
                        onActivated: root.tabRequested("board")
                    }
                    StatTile {
                        Layout.fillWidth: true
                        tileId: "waiting"
                        label: qsTr("Waiting for you")
                        glyph: "bell"
                        known: overview.waitingKnown
                        value: overview.waitingCount
                        announce: qsTr("Waiting for you")
                        onActivated: root.waitingKnown ? root.tabRequested("decisions") : root.tabRequested("board")
                    }
                }

                Loader {
                    id: peopleLoader
                    Layout.fillWidth: true
                    active: root.active
                    source: Qt.resolvedUrl("PeopleCard.qml")
                    onLoaded: {
                        if (item) {
                            item.context = root.context
                            item.visible = item.ready === true
                            item.height = item.ready === true ? undefined : 0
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

                EmptyState {
                    Layout.fillWidth: true
                    visible: overview.state === "refused" || overview.state === "error"
                    glyph: overview.state === "refused" ? "lock" : "alert-circle"
                    title: overview.state === "refused" ? qsTr("This project is not available") : qsTr("Could not load this project")
                    detail: overview.errorText
                }

                TaosButton {
                    objectName: "overviewRetry"
                    visible: overview.state === "error"
                    text: qsTr("Try again")
                    Layout.alignment: Qt.AlignHCenter
                    onClicked: overview.refresh()
                    accessibleName: qsTr("Try again")
                }

                Item { Layout.preferredHeight: Look.space5; Layout.fillWidth: true }
            }

            TaosText {
                anchors.centerIn: parent
                visible: overview.state === "loading" && overview.name === ""
                text: qsTr("Loading…")
                color: Look.textSecondary
                font.pixelSize: Look.body
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("Loading overview")
            }
        }
    }
}