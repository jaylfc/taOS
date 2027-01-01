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
    }

    // Expose engine as a property for delegates
    readonly property var engine: routinesEngine

    // The routine the form is editing (null = create)
    property var formRoutine: null

    function openForm() {
        const item = routineFormLoader.item;
        if (item) {
            item.engine = tabRoot.engine;
            item.sheet = tabRoot.narrow;
            item.routine = tabRoot.formRoutine;
            item.open();
        }
    }
    function newRoutine() { tabRoot.formRoutine = null; tabRoot.openForm(); }
    function editRoutine(routine) { tabRoot.formRoutine = routine; tabRoot.openForm(); }

    // Refresh when the tab is opened (again) or the project changes. With rows on screen the list
    // stays while the new answer comes; the skeleton only shows when there is nothing yet.
    function maybeRefresh() {
        if (tabRoot.active && context.projectId)
            engine.refresh()
    }
    onActiveChanged: maybeRefresh()
    Component.onCompleted: maybeRefresh()
    Connections {
        target: context
        function onProjectIdChanged() { tabRoot.maybeRefresh() }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Look.space3

        TaosButton {
            objectName: "newRoutineButton"
            visible: engine.canManage
            text: qsTr("New routine")
            variant: "primary"
            glyph: "plus"
            accessibleName: qsTr("New routine")
            Accessible.role: Accessible.Button
            implicitHeight: Look.phoneRoom(Window.width) ? Look.minHit : 34
            onClicked: tabRoot.newRoutine()
        }

        // The one error banner: a refused switch, run or delete
        StatusBanner {
            objectName: "routinesErrorBanner"
            Layout.fillWidth: true
            visible: engine.state === "ready" && engine.actionError !== ""
            text: engine.actionError
            tone: "danger"
            glyph: "alert"
            actionText: qsTr("Dismiss")
            onAction: engine.clearActionError()
        }

        // The card the last Run now made
        StatusBanner {
            id: runCard
            objectName: "routinesRunCard"
            Layout.fillWidth: true
            readonly property string cardId: engine.lastRunTask.id ? engine.lastRunTask.id : ""
            visible: engine.state === "ready" && runCard.cardId !== ""
            text: qsTr("Card created: %1").arg(engine.lastRunTask.title ? engine.lastRunTask.title : "")
            tone: "success"
            glyph: "check"
            actionText: qsTr("Open on the board")
            onAction: {
                const id = runCard.cardId
                engine.clearLastRun()
                tabRoot.board.selectCard(id)
            }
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
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: engine.state === "error"
            ColumnLayout {
                anchors.horizontalCenter: parent.horizontalCenter; anchors.verticalCenter: parent.verticalCenter
                width: Math.min(parent.width - Look.space6, 360)
                spacing: Look.space3
                EmptyState {
                    Layout.alignment: Qt.AlignHCenter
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
        }

        // Not owner / no access
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: engine.state === "notowner"
            EmptyState {
                anchors.horizontalCenter: parent.horizontalCenter; anchors.verticalCenter: parent.verticalCenter
                width: Math.min(parent.width - Look.space6, 360)
                glyph: "lock"
                title: qsTr("Only the owner manages routines")
                detail: qsTr("The routines on this project are open to the project's owner and to admins.")
            }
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
                        Layout.leftMargin: Look.space2; Layout.rightMargin: tabRoot.narrow ? Look.space4 : Look.space2
                        narrow: tabRoot.narrow
                        required property var modelData
                        routine: modelData
                        engine: tabRoot.engine
                        onEdit: tabRoot.editRoutine(modelData)
                    }
                }

                // Empty state when no routines
                EmptyState {
                    visible: engine.routines.length === 0
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: Look.space6
                    Layout.maximumWidth: Math.min(list.width - Look.space6, 360)
                    glyph: "refresh"
                    title: qsTr("No routines yet")
                    detail: qsTr("Create a routine to have tasks appear on a schedule, by webhook, or manually.")
                }
            }
        }
    }

    // The create/edit form: a dialog on a desktop, a bottom sheet on a phone.
    Loader { id: routineFormLoader; source: "RoutineForm.qml"; anchors.fill: parent }
}
