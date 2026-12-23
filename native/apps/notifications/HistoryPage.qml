// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

TaosWindow {
    id: win
    visible: true
    width: 480
    height: 720
    minimumWidth: 360
    minimumHeight: 460
    title: qsTr("Notification History")
    objectName: "notificationHistoryWindow"

    readonly property bool fromHistory: win.objectName === "notificationHistoryWindow"

    // History model and state
    TaosHttp {
        id: historyHttp
        property variant lastQuery: {}
        errorText: ""
    }

    PropertyAnalysis { id: pa } // placeholder for analysis

    // --- Back button at top left ---
    C.Button {
        id: backButton
        anchors.left: parent.left
        anchors.leftMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        implicitWidth: backLabel.implicitWidth + 24
        implicitHeight: 32
        text: qsTr("Back")
        flat: true
        onClicked: {
            // Return to inbox - switch back to the main notifications view
            feed.requestOpen("my.taos.notifications")
            win.close()
        }
        TaosText {
            id: backLabel
            text: qsTr("Back")
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    // --- Filter bar ---
    ColumnLayout {
        id: filterBar
        anchors { left: parent.left; right: parent.right; top: backButton.bottom; topMargin: 8; margins: 0 }
        spacing: 6

        // Search field
        TaosTextField {
            id: searchField
            objectName: "searchField"
            placeholderText: qsTr("Search notifications...")
            text: searchText
            Layout.fillWidth: true
            minimumHeight: 40
            font.pixelSize: Look.bodyLarge
            onTextChanged: {
                // 250ms debounce - start a timer, when it fires, apply search
                if (searchTimer.running) searchTimer.stop()
                searchTimer.start()
            }
           Timer { id: searchTimer; interval: 250; running: false; onTriggered: applyFilters() }
        }

        // Source filter
        TaosCombo {
            id: sourceFilterCombo
            visible: true
            Layout.fillWidth: true
            implicitHeight: 28
            accessibleName: qsTr("Filter by source")
            model: [qsTr("All sources")].concat(availableSources)
            currentIndex: model.indexOf(feed.sourceFilter) >= 0 ? model.indexOf(feed.sourceFilter) : 0
            onActivated: (i) => {
                if (i === 0) feed.sourceFilter = ""
                else feed.sourceFilter = model[i]
                applyFilters()
            }
        }

        // Level filter pills (one at a time as per rule 6)
        RowLayout {
            id: levelPills
            Layout.fillWidth: true
            spacing: 4
            visible: feed.levelFilter === "" || feed.levelFilter !== ""
            // Show only one level pill at a time
            // Currently selected level
            Pill {
                id: levelPillCurrent
                text: feed.levelFilter === "" ? qsTr("All") : feed.levelFilter.capitalize
                tone: feed.levelFilter === "" ? "neutral" : feed.levelFilter === "info" ? "info"
                    : feed.levelFilter === "success" ? "success" : feed.levelFilter === "warning" ? "warning" : "error"
                checked: feed.levelFilter !== ""
                onClicked: {
                    if (feed.levelFilter !== "") feed.levelFilter = ""
                    else feed.levelFilter = "info"  // default to info
                    applyFilters()
                }
            }
            // Quick level selection pills - only one can be selected at a time
            Pill { id: pillInfo; text: qsTr("Info"); tone: "info"; checked: feed.levelFilter === "info"
                   onClicked: { feed.levelFilter = "info"; applyFilters() } }
            Pill { id: pillSuccess; text: qsTr("Success"); tone: "success"; checked: feed.levelFilter === "success"
                   onClicked: { feed.levelFilter = "success"; applyFilters() } }
            Pill { id: pillWarning; text: qsTr("Warning"); tone: "warning"; checked: feed.levelFilter === "warning"
                   onClicked: { feed.levelFilter = "warning"; applyFilters() } }
            Pill { id: pillError; text: qsTr("Error"); tone: "error"; checked: feed.levelFilter === "error"
                   onClicked: { feed.levelFilter = "error"; applyFilters() } }
        }

        // Date range selector
        TaosCombo {
            id: dateFilterCombo
            Layout.fillWidth: true
            implicitHeight: 28
            accessibleName: qsTr("Filter by date")
            model: [qsTr("All time"), qsTr("Today"), qsTr("Last 7 days"), qsTr("Last 30 days"), qsTr("Custom")]
            currentIndex: dateRangeIndex
            onActivated: (i) => {
                dateRangeIndex = i
                if (i === 4) {  // Custom
                    // Show custom date picker - simplified for now
                } else {
                    setDateRange(i)
                }
                applyFilters()
            }
        }

        // State filter
        RowLayout {
            id: statePills
            Layout.fillWidth: true
            spacing: 4
            TaosButton {
                id: stateAll
                Layout.minimumWidth: 60
                Layout.minimumHeight: 24
                variant: "ghost"
                text: qsTr("All")
                checked: feed.stateFilter === "" || feed.stateFilter === "all"
                onClicked: { feed.stateFilter = ""; applyFilters() }
            }
            TaosButton {
                id: stateUnread
                Layout.minimumWidth: 60
                Layout.minimumHeight: 24
                variant: "ghost"
                text: qsTr("Unread")
                checked: feed.stateFilter === "unread"
                onClicked: { feed.stateFilter = "unread"; applyFilters() }
            }
            TaosButton {
                id: stateArchived
                Layout.minimumWidth: 60
                Layout.minimumHeight: 24
                variant: "ghost"
                text: qsTr("Archived")
                checked: feed.stateFilter === "archived"
                onClicked: { feed.stateFilter = "archived"; applyFilters() }
            }
        }

        // Clear filters button
        TaosButton {
            id: clearFiltersBtn
            text: qsTr("Clear filters")
            visible: feed.hasAnyFilter()
            onClicked: { clearAllFilters(); applyFilters() }
            Layout.fillWidth: true
        }
    }

    // --- List area ---
    ColumnLayout {
        anchors { left: parent.left; right: parent.right; top: filterBar.bottom; topMargin: 8; bottom: parent.bottom; bottomMargin: 8 }
        spacing: 0

        Flickable {
            id: listFlickable
            anchors.fill: parent
            anchorsMargins: 0
            clip: true
            contentWidth: width
            contentHeight: stack.height + 20
            boundsBehavior: Flickable.StopAtBounds
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Notification history list")
            C.ScrollBar.vertical: C.ScrollBar {
                active: true
                policy: C.ScrollBar.AsNeeded
                contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar }
                Behavior on opacity { NumberAnimation { duration: Look.base } }
            }

            Column {
                id: stack
                y: 10
                width: listFlickable.width
                move: Transition { NumberAnimation { properties: "y"; duration: Look.base; easing.type: Easing.OutCubic } }
                Repeater {
                    id: rowRepeater
                    model: historyModel
                    delegate: HistoryRow {
                        store: feed
                        modelData: modelData
                        index: index
                        onTappedExpand: handleRowExpand(index)
                    }
                }
            }
        }

        // Loading state
        TaosText {
            visible: listCount === 0 && !historyLoaded && errorText === ""
            anchors.centerIn: parent
            text: qsTr("Loading...")
            color: Look.textTertiary
        }

        // Empty state - nothing matches
        EmptyState {
            anchors.centerIn: parent
            visible: listCount === 0 && historyLoaded && totalCount === 0 && errorText === ""
            glyph: "filter"
            title: qsTr("Nothing matches")
            detail: qsTr("No notification fits these filters.")
            Layout.alignment: Qt.AlignHCenter
        }

        // Empty state - no notifications yet
        EmptyState {
            anchors.centerIn: parent
            visible: listCount === 0 && !historyLoaded && errorText === ""
            glyph: "bell"
            title: qsTr("No history")
            detail: qsTr("No notifications have been archived yet.")
            Layout.alignment: Qt.AlignHCenter
        }

        // Error state
        ColumnLayout {
            id: errorState
            anchors.centerIn: parent
            spacing: 12
            visible: listCount === 0 && errorText !== ""
            EmptyState { glyph: "alert"; tone: "error"; title: qsTr("Can't load history"); detail: errorText; Layout.alignment: Qt.AlignHCenter }
            TaosButton { text: qsTr("Try again"); onClicked: refreshHistory(); Layout.alignment: Qt.AlignHCenter }
        }

        // Load more at bottom when has more rows
        TaosButton {
            visible: listCount > 0 && historyLoaded && totalCount > listCount && nextBefore !== ""
            anchors { verticalCenter: parent.bottom; horizontalCenter: parent.horizontalCenter; verticalMargin: 8 }
            text: qsTr("Load more")
            onClicked: loadMoreHistory()
            enabled: !loadingMore
        }

        // Failed load more keeps rows
        Rectangle {
            visible: listCount > 0 && errorText !== "" && loadingMore
            anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; topMargin: 8 }
            radius: 12; height: 24; width: staleText.implicitWidth + 24
            color: Look.tint(Look.warning, 0.2); border.width: 1; border.color: Look.tint(Look.warning, 0.4)
            TaosText { id: staleText; anchors.centerIn: parent; text: qsTr("Load more failed. Showing the last list.")
                       font.pixelSize: Look.caption; color: Look.warning }
        }
    }
}