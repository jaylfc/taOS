// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Full list of current and recent tasks with filter Segmented + search + ActivityFeed.
Flickable {
    id: root
    required property var engine
    property bool phone: false
    property bool showInlineFeed: true
    property string selectedJobId: ""

    signal openJob(string jobId)

    property string filterId: "all"
    property string searchQuery: ""

    contentHeight: col.implicitHeight + Look.space6
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    function filteredJobs() {
        const list = root.engine.allJobs || []
        const q = root.searchQuery.trim().toLowerCase()
        const out = []
        for (let i = 0; i < list.length; i++) {
            const j = list[i]
            const st = j.status || ""
            if (root.filterId === "running" && st !== "running" && st !== "starting") continue
            if (root.filterId === "waiting" && st !== "queued" && st !== "blocked") continue
            if (root.filterId === "finished" && st !== "done" && st !== "cancelled") continue
            if (root.filterId === "problems" && st !== "failed") continue
            if (q !== "") {
                const hay = ((j.title || "") + " " + (j.requester || "") + " " + (j.cardName || "") + " " + (j.model || "")).toLowerCase()
                if (hay.indexOf(q) < 0) continue
            }
            out.push(j)
        }
        return out
    }

    function statusChipText(st) {
        if (st === "running" || st === "starting") return qsTr("Running")
        if (st === "queued" || st === "blocked") return qsTr("Waiting")
        if (st === "done") return qsTr("Done")
        if (st === "failed") return qsTr("Problem")
        if (st === "cancelled") return qsTr("Cancelled")
        return st
    }

    function statusChipTone(st) {
        if (st === "running" || st === "starting") return "accent"
        if (st === "done") return "success"
        if (st === "failed") return "danger"
        return "neutral"
    }

    ColumnLayout {
        id: col
        width: Math.min(parent.width, Look.contentMax)
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Look.space4

        // Filter bar + search
        Flow {
            Layout.fillWidth: true
            Layout.topMargin: Look.phoneRoom(Window.width) ? 6 : 0
            spacing: Look.space3

            Segmented {
                accessibleName: qsTr("Filter tasks")
                currentId: root.filterId
                model: [
                    { id: "all", text: qsTr("All") },
                    { id: "running", text: qsTr("Running") },
                    { id: "waiting", text: qsTr("Waiting") },
                    { id: "finished", text: qsTr("Finished") },
                    { id: "problems", text: qsTr("Problems") }
                ]
                onActivated: function(id) { root.filterId = id }
            }

            TaosField {
                width: root.phone ? col.width : 240
                placeholderText: qsTr("Search tasks")
                accessibleName: qsTr("Search tasks")
                text: root.searchQuery
                onTextEdited: root.searchQuery = text
            }
        }

        // Empty state
        EmptyState {
            visible: root.filteredJobs().length === 0
            Layout.fillWidth: true
            Layout.topMargin: Look.space4
            glyph: "history"
            title: root.searchQuery.trim() !== "" || root.filterId !== "all"
                   ? qsTr("No matching tasks")
                   : qsTr("No tasks yet")
            detail: root.searchQuery.trim() !== "" || root.filterId !== "all"
                  ? qsTr("Try clearing the filter or search text.")
                  : qsTr("Ask an agent to make an image and it will show up here.")
        }

        // Task list
        GlassPanel {
            visible: root.filteredJobs().length > 0
            Layout.fillWidth: true
            implicitHeight: listCol.implicitHeight + Look.space2 * 2
            radius: Look.radiusCard

            ColumnLayout {
                id: listCol
                anchors { fill: parent; margins: Look.space2 }
                spacing: 2

                Repeater {
                    model: root.filteredJobs()
                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool selected: root.selectedJobId === modelData.id
                        Layout.fillWidth: true
                        implicitHeight: Math.max(root.phone ? 56 : 48, row.implicitHeight + Look.space2 * 2)
                        radius: Look.radiusControl
                        color: selected ? Look.selection : (itemMouse.containsMouse ? Look.hover : "transparent")
                        Behavior on color { ColorAnimation { duration: Look.fast } }

                        MouseArea {
                            id: itemMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.openJob(modelData.id)
                        }

                        RowLayout {
                            id: row
                            anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3; topMargin: Look.space2; bottomMargin: Look.space2 }
                            spacing: Look.space3

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                TaosText {
                                    Layout.fillWidth: true
                                    text: modelData.title || ""
                                    font.pixelSize: Look.bodyMedium
                                    font.weight: Font.Medium
                                    color: Look.text
                                    elide: Text.ElideRight
                                }
                                TaosText {
                                    Layout.fillWidth: true
                                    text: (modelData.requester || "")
                                          + ((modelData.status === "failed" && (modelData.plainFailure || "") !== "")
                                             ? " \u00b7 " + modelData.plainFailure : "")
                                    font.pixelSize: root.phone ? Look.body : Look.small
                                    color: modelData.status === "failed" ? Look.danger : Look.textSecondary
                                    elide: Text.ElideRight
                                }
                            }

                            Chip {
                                visible: (modelData.cardName || "") !== ""
                                text: modelData.cardName || ""
                                tone: "neutral"
                            }

                            Chip {
                                text: root.statusChipText(modelData.status || "")
                                tone: root.statusChipTone(modelData.status || "")
                            }

                            TaosText {
                                text: (modelData.status === "queued" || modelData.status === "blocked")
                                      ? (modelData.waitText || "")
                                      : (modelData.durationText || "")
                                font.pixelSize: root.phone ? Look.body : Look.small
                                color: Look.textSecondary
                                tabular: true
                            }
                        }
                    }
                }
            }
        }

        // Activity feed below on desktop/phone
        ActivityFeed {
            visible: root.showInlineFeed && root.engine.feed && root.engine.feed.length > 0
            Layout.fillWidth: true
            entries: root.engine.feed
        }
    }
}
