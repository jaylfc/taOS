// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Desktop (>= 700 px) and Ultrawide (>= 2200 px) shell for taOStask.
Item {
    id: root
    required property var engine
    property string currentSection: "now"     // now | tasks | priorities | placement | settings
    property string selectedJobId: ""
    property bool mid: false                  // 700..899 icon rail
    property bool ultrawide: false            // >= 2200 fixed right ActivityFeed column

    signal sectionSelected(string id)
    signal compactRequested()

    readonly property bool showWholeAppEmpty: engine.queueOff || engine.queueNotConfigured

    function sectionTitle() {
        if (currentSection === "tasks") return qsTr("Tasks")
        if (currentSection === "priorities") return qsTr("Priorities")
        if (currentSection === "placement") return qsTr("Placement")
        if (currentSection === "settings") return qsTr("Settings")
        return qsTr("Now")
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Left Sidebar (200 px full or 56 px rail on mid widths)
        Rectangle {
            Layout.preferredWidth: root.mid ? 60 : 204
            Layout.fillHeight: true
            color: Look.surface

            Rectangle {
                anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
                width: 1
                color: Look.hairline
            }

            ColumnLayout {
                anchors { fill: parent; margins: Look.space3 }
                spacing: Look.space1

                // App identity
                RowLayout {
                    Layout.fillWidth: true
                    Layout.bottomMargin: Look.space3
                    Layout.leftMargin: root.mid ? 4 : Look.space2
                    spacing: Look.space2

                    Glyph { name: "cpu"; size: 18; color: Look.accent }
                    TaosText {
                        visible: !root.mid
                        text: qsTr("taOStask")
                        font.pixelSize: Look.title
                        font.weight: Font.DemiBold
                        color: Look.text
                    }
                }

                SidebarItem {
                    Layout.fillWidth: true
                    glyph: "cpu"
                    text: root.mid ? "" : qsTr("Now")
                    count: (!root.mid && root.engine.activeCount > 0) ? String(root.engine.activeCount) : ""
                    current: root.currentSection === "now"
                    onClicked: root.sectionSelected("now")
                }
                SidebarItem {
                    Layout.fillWidth: true
                    glyph: "history"
                    text: root.mid ? "" : qsTr("Tasks")
                    current: root.currentSection === "tasks"
                    onClicked: root.sectionSelected("tasks")
                }
                SidebarItem {
                    Layout.fillWidth: true
                    glyph: "rows"
                    text: root.mid ? "" : qsTr("Priorities")
                    count: (!root.mid && root.engine.waitingCount > 0) ? String(root.engine.waitingCount) : ""
                    current: root.currentSection === "priorities"
                    onClicked: root.sectionSelected("priorities")
                }
                SidebarItem {
                    Layout.fillWidth: true
                    glyph: "grid"
                    text: root.mid ? "" : qsTr("Placement")
                    current: root.currentSection === "placement"
                    onClicked: root.sectionSelected("placement")
                }
                SidebarItem {
                    Layout.fillWidth: true
                    glyph: "sliders"
                    text: root.mid ? "" : qsTr("Settings")
                    current: root.currentSection === "settings"
                    onClicked: root.sectionSelected("settings")
                }

                Item { Layout.fillHeight: true }

                // Compact ambient toggle at bottom of sidebar
                SidebarItem {
                    Layout.fillWidth: true
                    glyph: "minimize"
                    text: root.mid ? "" : qsTr("Compact view")
                    onClicked: root.compactRequested()
                }
            }
        }

        // Main content column + optional TaskDetail Inspector + optional ultrawide ActivityFeed
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Top status banners (stream down / fallback / stale)
            StatusBanner {
                Layout.fillWidth: true
                text: root.engine.stale && root.engine.staleSince !== ""
                      ? qsTr("Showing what we last saw at %1.").arg(root.engine.staleSince)
                      : ""
                tone: "warning"
                glyph: "wifi-off"
            }
            StatusBanner {
                Layout.fillWidth: true
                text: root.engine.streamDown && !root.engine.reconnecting
                      ? qsTr("Live updates paused. Reconnecting.")
                      : (root.engine.fallbackMode ? qsTr("Live updates are not available on this taOS yet.") : "")
                tone: "neutral"
                glyph: "refresh"
                actionText: qsTr("Refresh")
                onAction: root.engine.refresh()
            }

            // Header bar
            Item {
                Layout.fillWidth: true
                implicitHeight: headerRow.implicitHeight + Look.space4 * 2

                RowLayout {
                    id: headerRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: Look.space5; rightMargin: Look.space5 }
                    spacing: Look.space3

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        TaosText {
                            text: root.sectionTitle()
                            font.pixelSize: Look.pageTitle
                            font.weight: Font.DemiBold
                            color: Look.text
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

                    // Sample data chip + scenario selector (only in --sample mode)
                    RowLayout {
                        visible: root.engine.sampleMode
                        spacing: Look.space2
                        Chip {
                            text: qsTr("Sample data")
                            tone: "neutral"
                        }
                        TaosCombo {
                            Layout.preferredWidth: 168
                            accessibleName: qsTr("Sample scenario")
                            model: root.engine.sampleScenarios
                            textRole: "label"
                            valueRole: "id"
                            currentIndex: {
                                const list = root.engine.sampleScenarios || []
                                for (let i = 0; i < list.length; i++) {
                                    if (list[i].id === root.engine.sampleScenario) return i
                                }
                                return 0
                            }
                            onActivated: {
                                const list = root.engine.sampleScenarios || []
                                if (currentIndex >= 0 && currentIndex < list.length)
                                    root.engine.startSample(list[currentIndex].id)
                            }
                        }
                    }

                    // Live indicator pill (dot pulses ONLY while live && activeCount > 0)
                    Rectangle {
                        visible: !root.engine.sampleMode && root.engine.live
                        implicitHeight: 24
                        implicitWidth: liveRow.implicitWidth + 16
                        radius: 12
                        color: Look.field
                        border.width: 1
                        border.color: Look.hairline
                        RowLayout {
                            id: liveRow
                            anchors.centerIn: parent
                            spacing: 6
                            Rectangle {
                                id: liveDot
                                width: 7; height: 7; radius: 3.5
                                color: Look.live
                                opacity: 1.0
                                SequentialAnimation on opacity {
                                    running: root.engine.live && root.engine.activeCount > 0 && Look.pulse > 0
                                    loops: Animation.Infinite
                                    NumberAnimation { from: 1.0; to: 0.45; duration: Look.pulse / 2; easing.type: Easing.InOutSine }
                                    NumberAnimation { from: 0.45; to: 1.0; duration: Look.pulse / 2; easing.type: Easing.InOutSine }
                                }
                            }
                            TaosText {
                                text: qsTr("Live")
                                font.pixelSize: Look.caption
                                font.weight: Font.Medium
                                color: Look.textSecondary
                            }
                        }
                    }

                    TaosButton {
                        variant: "ghost"
                        compact: true
                        glyph: "refresh"
                        text: qsTr("Refresh")
                        onClicked: root.engine.refresh()
                    }
                }

                Rectangle {
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                    height: 1
                    color: Look.hairline
                }
            }

            // Whole-app empty states (queueOff 404 or queueNotConfigured 503)
            Item {
                visible: root.showWholeAppEmpty
                Layout.fillWidth: true
                Layout.fillHeight: true

                EmptyState {
                    visible: root.engine.queueOff
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 48, 420)
                    glyph: "lock"
                    title: qsTr("The task queue is not turned on")
                    detail: qsTr("It is still in preview on this taOS. An admin can turn it on.")
                }

                ColumnLayout {
                    visible: root.engine.queueNotConfigured && !root.engine.queueOff
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 48, 420)
                    spacing: Look.space3

                    EmptyState {
                        Layout.fillWidth: true
                        glyph: "alert"
                        tone: "warning"
                        title: qsTr("The task queue needs setting up")
                        detail: qsTr("Choose an image engine so tasks know where to run.")
                    }
                    TaosButton {
                        visible: root.engine.viewerIsAdmin
                        Layout.alignment: Qt.AlignHCenter
                        variant: "primary"
                        text: qsTr("Open Settings")
                        onClicked: root.sectionSelected("settings")
                    }
                }
            }

            // Active view + Inspector + Ultrawide right ActivityFeed
            RowLayout {
                visible: !root.showWholeAppEmpty
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    NowView {
                        anchors { fill: parent; margins: Look.space5; bottomMargin: 0 }
                        visible: root.currentSection === "now"
                        engine: root.engine
                        phone: false
                        showInlineFeed: !root.ultrawide
                        onOpenJob: function(id) { root.selectedJobId = id }
                        onOpenPriorities: root.sectionSelected("priorities")
                    }

                    TasksView {
                        anchors { fill: parent; margins: Look.space5; bottomMargin: 0 }
                        visible: root.currentSection === "tasks"
                        engine: root.engine
                        phone: false
                        showInlineFeed: !root.ultrawide
                        selectedJobId: root.selectedJobId
                        onOpenJob: function(id) { root.selectedJobId = id }
                    }

                    PrioritiesView {
                        anchors { fill: parent; margins: Look.space5; bottomMargin: 0 }
                        visible: root.currentSection === "priorities"
                        engine: root.engine
                        phone: false
                        onOpenJob: function(id) { root.selectedJobId = id }
                    }

                    PlacementView {
                        anchors { fill: parent; margins: Look.space5 }
                        visible: root.currentSection === "placement"
                        engine: root.engine
                        phone: false
                    }

                    SettingsView {
                        anchors { fill: parent; margins: Look.space5; bottomMargin: 0 }
                        visible: root.currentSection === "settings"
                        engine: root.engine
                        phone: false
                    }
                }

                // TaskDetail Inspector side pane
                TaskDetail {
                    readonly property bool open: root.selectedJobId !== ""
                    visible: open
                    Layout.preferredWidth: open ? 380 : 0
                    Layout.minimumWidth: open ? 380 : 0
                    Layout.maximumWidth: open ? 380 : 0
                    Layout.fillHeight: true
                    engine: root.engine
                    jobId: root.selectedJobId
                    fullScreen: false
                    onCloseRequested: root.selectedJobId = ""
                    onOpenPlacement: {
                        root.selectedJobId = ""
                        root.sectionSelected("placement")
                    }
                }

                // Ultrawide fixed right-hand ActivityFeed column (>= 2200 px)
                Item {
                    readonly property bool showFeed: root.ultrawide && root.selectedJobId === ""
                    visible: showFeed
                    Layout.preferredWidth: showFeed ? 440 : 0
                    Layout.minimumWidth: showFeed ? 360 : 0
                    Layout.maximumWidth: showFeed ? 480 : 0
                    Layout.fillHeight: true

                    Rectangle {
                        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                        width: 1
                        color: Look.hairline
                    }

                    ActivityFeed {
                        anchors { fill: parent; margins: Look.space4 }
                        entries: root.engine.feed
                        fillHeight: true
                    }
                }
            }
        }
    }
}
