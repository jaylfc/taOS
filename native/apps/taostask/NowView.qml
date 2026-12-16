// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Default hero view ("Now"): one GpuLane per graphics card, "Waiting for any card" strip,
// and ActivityFeed below (hidden on ultrawide where ActivityFeed lives in the right column).
Flickable {
    id: root
    required property var engine
    property bool phone: false
    property bool showInlineFeed: true

    signal openJob(string jobId)
    signal openPriorities()
    signal openWaitingSheet(var laneData)

    contentHeight: col.implicitHeight + Look.space6
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: col
        width: Math.min(parent.width, Look.contentMax)
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Look.space4

        // Loading skeletons (two lane-shaped skeletons, no spinner)
        ColumnLayout {
            visible: root.engine.loading && root.engine.deviceCount === 0
            Layout.fillWidth: true
            spacing: Look.space4

            Repeater {
                model: 2
                delegate: GlassPanel {
                    Layout.fillWidth: true
                    implicitHeight: 170
                    radius: Look.radiusCard
                    ColumnLayout {
                        anchors { fill: parent; margins: Look.space4 }
                        spacing: Look.space3
                        RowLayout {
                            Layout.fillWidth: true
                            Skeleton { Layout.preferredWidth: 160; height: 22; radius: 6 }
                            Item { Layout.fillWidth: true }
                            Skeleton { Layout.preferredWidth: 140; height: 16; radius: 6 }
                        }
                        Skeleton { Layout.fillWidth: true; height: 10; radius: 5 }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Look.space3
                            Skeleton { Layout.preferredWidth: 220; height: 76; radius: Look.radiusControl }
                            Skeleton { Layout.fillWidth: true; height: 76; radius: Look.radiusControl }
                        }
                    }
                }
            }
        }

        // Empty state when no graphics cards are found (0-GPU / CPU-only machine)
        EmptyState {
            visible: !root.engine.loading && root.engine.deviceCount === 0
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: Look.space6 * 2
            glyph: "cpu"
            title: qsTr("No graphics card found")
            detail: qsTr("taOStask shows the work your graphics cards do. This machine does not seem to have one taOS can use.")
        }

        // One GpuLane per graphics card
        ColumnLayout {
            visible: root.engine.deviceCount > 0
            Layout.fillWidth: true
            spacing: Look.space4
            opacity: root.engine.reconnecting ? 0.6 : 1.0
            Behavior on opacity { NumberAnimation { duration: Look.base } }

            Repeater {
                model: root.engine.lanes
                delegate: GpuLane {
                    required property var modelData
                    Layout.fillWidth: true
                    lane: modelData
                    actionsEnabled: !root.engine.reconnecting
                    phone: root.phone
                    errorJobId: root.engine.actionErrorJobId
                    errorText: root.engine.actionError
                    onOpenJob: function(id) { root.openJob(id) }
                    onBumpRequested: function(id) { root.engine.bumpToFront(id) }
                    onCancelRequested: function(id) { root.engine.cancelTask(id) }
                    onOpenAllPriorities: root.openPriorities()
                    onOpenWaitingSheet: function(ld) { root.openWaitingSheet(ld) }
                }
            }
        }

        // Waiting for any card strip (jobs with no assigned device yet)
        GlassPanel {
            visible: root.engine.waitingAnyCard && root.engine.waitingAnyCard.length > 0
            Layout.fillWidth: true
            implicitHeight: anyCol.implicitHeight + Look.space4 * 2
            radius: Look.radiusCard
            opacity: root.engine.reconnecting ? 0.6 : 1.0

            ColumnLayout {
                id: anyCol
                anchors { fill: parent; margins: Look.space4 }
                spacing: Look.space2

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    TaosText {
                        text: qsTr("Waiting for any card")
                        font.pixelSize: Look.cardTitle
                        font.weight: Font.DemiBold
                        color: Look.text
                    }
                    Chip {
                        text: String(root.engine.waitingAnyCard ? root.engine.waitingAnyCard.length : 0)
                        tone: "neutral"
                    }
                    Item { Layout.fillWidth: true }
                }

                Repeater {
                    model: root.engine.waitingAnyCard || []
                    delegate: JobToken {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        job: modelData
                        isFirstInLine: index === 0
                        actionsEnabled: !root.engine.reconnecting
                        phone: root.phone
                        inlineError: (root.engine.actionErrorJobId === modelData.id) ? root.engine.actionError : ""
                        onOpenJob: function(id) { root.openJob(id) }
                        onBumpRequested: function(id) { root.engine.bumpToFront(id) }
                        onCancelRequested: function(id) { root.engine.cancelTask(id) }
                    }
                }
            }
        }

        // Collapsible activity feed below lanes on desktop/phone (ultrawide shows right column)
        ActivityFeed {
            visible: root.showInlineFeed && !root.engine.loading && root.engine.deviceCount > 0
            Layout.fillWidth: true
            collapsible: !root.phone
            entries: root.engine.feed
        }
    }
}
