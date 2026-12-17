// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Phone layout (< 700 px): BottomTabBar (Now / Tasks / Placement), gear Settings,
// bottom waiting sheet, and fullScreen TaskDetail Inspector. Min text 13 px, 48 px targets.
Item {
    id: root
    required property var engine
    property string currentSection: "now"     // now | tasks | placement | settings
    property string selectedJobId: ""
    property var waitingSheetLane: null

    signal sectionSelected(string id)

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Top phone header
        Item {
            Layout.fillWidth: true
            implicitHeight: 58

            RowLayout {
                anchors { fill: parent; leftMargin: Look.space4; rightMargin: Look.space3 }
                spacing: Look.space2

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    TaosText {
                        text: root.currentSection === "tasks" ? qsTr("Tasks")
                            : root.currentSection === "placement" ? qsTr("Placement")
                            : root.currentSection === "settings" ? qsTr("Settings")
                            : qsTr("taOStask")
                        font.pixelSize: Look.heading
                        font.weight: Font.DemiBold
                        color: Look.text
                        elide: Text.ElideRight
                    }
                    TaosText {
                        text: root.engine.headerSummary
                        font.pixelSize: Look.body
                        color: Look.textSecondary
                        tabular: true
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }

                Chip {
                    visible: root.engine.sampleMode
                    text: qsTr("Sample data")
                    tone: "neutral"
                }

                TaosButton {
                    variant: "ghost"
                    implicitWidth: 48
                    implicitHeight: 48
                    glyph: "sliders"
                    accessibleName: qsTr("Settings")
                    onClicked: root.sectionSelected(root.currentSection === "settings" ? "now" : "settings")
                }
            }

            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: 1
                color: Look.hairline
            }
        }

        // Banners
        StatusBanner {
            Layout.fillWidth: true
            text: root.engine.fallbackMode ? qsTr("Live updates are not available on this taOS yet.") : ""
            tone: "neutral"
            glyph: "refresh"
            actionText: qsTr("Refresh")
            onAction: root.engine.refresh()
        }

        // Content stack
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            NowView {
                anchors { fill: parent; margins: Look.space3; bottomMargin: 0 }
                visible: root.currentSection === "now"
                engine: root.engine
                phone: true
                showInlineFeed: true
                onOpenJob: function(id) { root.selectedJobId = id }
                onOpenPriorities: root.sectionSelected("tasks")
                onOpenWaitingSheet: function(ld) { root.waitingSheetLane = ld }
            }

            TasksView {
                anchors { fill: parent; margins: Look.space3; bottomMargin: 0 }
                visible: root.currentSection === "tasks"
                engine: root.engine
                phone: true
                showInlineFeed: true
                selectedJobId: root.selectedJobId
                onOpenJob: function(id) { root.selectedJobId = id }
            }

            PlacementView {
                anchors { fill: parent; margins: Look.space3 }
                visible: root.currentSection === "placement"
                engine: root.engine
                phone: true
            }

            SettingsView {
                anchors { fill: parent; margins: Look.space3; bottomMargin: 0 }
                visible: root.currentSection === "settings"
                engine: root.engine
                phone: true
            }
        }

        // BottomTabBar (Now / Tasks / Placement)
        BottomTabBar {
            Layout.fillWidth: true
            currentId: root.currentSection === "settings" ? "now" : root.currentSection
            model: [
                { id: "now", text: qsTr("Now"), glyph: "cpu" },
                { id: "tasks", text: qsTr("Tasks"), glyph: "history" },
                { id: "placement", text: qsTr("Placement"), glyph: "grid" }
            ]
            onActivated: function(id) { root.sectionSelected(id) }
        }
    }

    // Bottom waiting sheet (phone)
    Item {
        visible: root.waitingSheetLane !== null
        anchors.fill: parent

        Rectangle {
            anchors.fill: parent
            color: Look.scrim
            MouseArea {
                anchors.fill: parent
                onClicked: root.waitingSheetLane = null
            }
        }

        GlassPanel {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Look.space3 }
            implicitHeight: Math.min(parent.height * 0.7, sheetCol.implicitHeight + Look.space4 * 2)
            radius: Look.radiusCard

            ColumnLayout {
                id: sheetCol
                anchors { fill: parent; margins: Look.space4 }
                spacing: Look.space3

                RowLayout {
                    Layout.fillWidth: true
                    TaosText {
                        Layout.fillWidth: true
                        text: root.waitingSheetLane
                              ? qsTr("Waiting on %1").arg(root.waitingSheetLane.shortName || "")
                              : qsTr("Waiting")
                        font.pixelSize: Look.cardTitle
                        font.weight: Font.DemiBold
                        color: Look.text
                    }
                    TaosButton {
                        variant: "ghost"
                        implicitWidth: 48
                        implicitHeight: 48
                        glyph: "x"
                        accessibleName: qsTr("Close")
                        onClicked: root.waitingSheetLane = null
                    }
                }

                Repeater {
                    model: root.waitingSheetLane ? (root.waitingSheetLane.waiting || []) : []
                    delegate: JobToken {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        job: modelData
                        isFirstInLine: index === 0
                        actionsEnabled: !root.engine.reconnecting
                        phone: true
                        inlineError: (root.engine.actionErrorJobId === modelData.id) ? root.engine.actionError : ""
                        onOpenJob: function(id) {
                            root.waitingSheetLane = null
                            root.selectedJobId = id
                        }
                        onBumpRequested: function(id) { root.engine.bumpToFront(id) }
                        onCancelRequested: function(id) { root.engine.cancelTask(id) }
                    }
                }
            }
        }
    }

    // Full-screen TaskDetail Inspector on phone
    TaskDetail {
        visible: root.selectedJobId !== ""
        anchors.fill: parent
        engine: root.engine
        jobId: root.selectedJobId
        fullScreen: true
        onCloseRequested: root.selectedJobId = ""
        onOpenPlacement: {
            root.selectedJobId = ""
            root.sectionSelected("placement")
        }
    }
}
