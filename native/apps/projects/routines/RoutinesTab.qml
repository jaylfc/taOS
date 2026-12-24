// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// The Routines tab: shows the project's scheduled routines. Each row has the title, trigger kind,
// schedule in words (cron), assignee, last/next run, an enabled switch, Run now and Delete.
Item {
    id: tabRoot
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: stop polling then
    required property var startupArgs
    objectName: "routinesTab"

    RoutinesEngine {
        id: routinesEngine
        objectName: "routinesEngine"
        projectId: context.projectId
        onStateChanged: if (state === "ready" && active) {} // loaded
    }

    // Expose engine as a property for delegates
    readonly property var engine: routinesEngine

    // Refresh when the tab becomes active or project changes
    function maybeRefresh() {
        if (active && context.projectId && engine.state !== "ready")
            engine.refresh()
    }
    onActiveChanged: maybeRefresh()
    Component.onCompleted: maybeRefresh()
    Connections {
        target: context
        onProjectIdChanged: maybeRefresh()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Look.space3

        // Error banners (hoisted to tab level so they appear once, not per row)
        StatusBanner {
            Layout.fillWidth: true
            visible: engine.state === "ready" && engine.triggerError !== ""
            text: engine.triggerError
            tone: "danger"
            glyph: "alert"
            actionText: qsTr("Dismiss")
            onAction: engine.clearActionError()
        }

        StatusBanner {
            Layout.fillWidth: true
            visible: engine.state === "ready" && engine.actionError !== ""
            text: engine.actionError
            tone: "danger"
            glyph: "alert"
            actionText: qsTr("Dismiss")
            onAction: engine.clearActionError()
        }

        // Loading state with Skeleton
        ColumnLayout {
            visible: engine.state === "loading"
            spacing: Look.space3
            Repeater {
                model: 4
                delegate: ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Look.space3
                    Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 72; radius: Look.radiusControl }
                    Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 48; radius: Look.radiusControl }
                    Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 28; radius: Look.radiusControl }
                    Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 28; radius: Look.radiusControl }
                }
            }
        }

        // Error state
        ColumnLayout {
            anchors.centerIn: parent
            visible: engine.state === "error"
            spacing: Look.space3
            EmptyState {
                glyph: "wifi-off"
                tone: "warning"
                title: qsTr("Routines could not be loaded")
                detail: engine.errorText
            }
            TaosButton {
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Try again")
                onClicked: engine.refresh()
            }
        }

        // Not owner / no access
        EmptyState {
            anchors.centerIn: parent
            width: Math.min(parent.width - Look.space6, 360)
            visible: engine.state === "notowner"
            glyph: "lock"
            title: qsTr("Only the owner manages routines")
            detail: qsTr("The routines on this project are open to the project's owner and to admins.")
        }

        // Ready state: list of routines
        C.ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: engine.state === "ready"
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                id: list
                width: parent.width
                spacing: Look.space1

                Repeater {
                    model: engine.routines
                    delegate: RoutineRow {
                        Layout.fillWidth: true
                        Layout.leftMargin: Look.space2; Layout.rightMargin: Look.space2
                        narrow: tabRoot.narrow
                        required property var modelData
                        routine: modelData
                        engine: tabRoot.engine
                    }
                }

                // Empty state when no routines
                ColumnLayout {
                    visible: engine.routines.length === 0
                    anchors.centerIn: parent
                    spacing: Look.space3
                    EmptyState {
                        glyph: "refresh"
                        title: qsTr("No routines yet")
                        detail: qsTr("Create a routine on the web to have tasks appear on a schedule, by webhook, or manually.")
                    }
                }
            }
        }
    }
}
