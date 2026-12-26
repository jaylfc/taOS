// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0

// The Members tab: the project's people and agents with their lead, names and canvas rights, the existing
// list and invite flow, and details for the chosen member. On desktop the chosen member's details sit
// beside the list; on a phone they open as a page with Back. The Members dialog (MembersPanel.qml) stays
// for quick access from the board.
//
// The list rows come from MembersList.qml (not edited here). That component has no selection signal and
// its rows are not clickable for anything but remove, so the tab chooses a member with a picker built
// from the shared ListRow over the same engine; the details pane is fed from MembersAdmin, the engine for
// the four actions this tab owns (lead, rename by canonical id, canvas rights).
//
// `context` is the Projects app's ProjectContext: its projectId and its name are on the object itself, so
// the page reads them the way the rest of the app does.
FocusScope {
    id: root
    property var context
    property var board
    property bool narrow: false
    property bool mid: false
    property bool active: true
    property var startupArgs: []

    objectName: "membersTab"
    focus: true

    property string chosenId: ""    // the member whose details are shown; empty means none chosen
    property string view: "list"   // list | details

    readonly property bool detailsOpen: root.view === "details" && root.chosenId !== ""

    // The page does no work while `active` is false: both engines idle, and they load again when the tab
    // comes back.
    MembersAdmin {
        id: admin
        objectName: "membersAdmin"
        projectId: root.context.projectId
        active: root.active
        onMembersChanged: if (root.chosenId !== "" && !admin.member(root.chosenId)) root.chosenId = ""
    }

    MembersEngine {
        id: members
        objectName: "membersEngine"
        projectId: root.context.projectId
        onMintedChanged: if (root.visible && Object.keys(minted).length > 0) root.view = "list"
        onProjectIdChanged: if (root.visible) { root.view = "list"; root.chosenId = ""; members.refresh() }
    }

    onActiveChanged: {
        if (active) { admin.refresh(); members.refresh() }
        else admin.setActive(false)
    }

    function openDetails(id) {
        if (id === "")
            return;
        root.chosenId = id;
        root.view = "details";
    }
    function closeDetails() {
        root.view = "list";
        root.chosenId = "";
    }
    function retry() { admin.retry(); members.refresh(); }
    function bindDetails(item, narrow) {
        if (!item)
            return
        item.narrow = narrow
        item.mid = root.mid
        item.admin = admin
        item.memberId = root.chosenId
        item.close.connect(root.closeDetails)
    }

    // ---- header -------------------------------------------------------------------------------
    ColumnLayout {
        id: header
        anchors {
            top: parent.top
            left: parent.left
            right: parent.right
            margins: root.narrow ? Look.space3 : Look.space5
        }
        spacing: Look.space2

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            TaosText {
                text: qsTr("Members")
                font.pixelSize: root.narrow ? Look.phoneTitle : Look.pageTitle
                font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
                Accessible.name: qsTr("Members")
            }
            TaosText {
                id: projectName
                text: root.context.name
                visible: text !== ""
                color: Look.textSecondary
                font.pixelSize: Look.body
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            TaosButton {
                objectName: "membersRetry"
                visible: admin.state === "error"
                text: qsTr("Try again")
                glyph: "refresh"
                variant: "secondary"
                onClicked: root.retry()
            }
            TaosButton {
                objectName: "membersClose"
                visible: root.view === "details"
                glyph: "arrow-left"
                variant: "ghost"
                compact: !root.narrow
                accessibleName: qsTr("Back to the members list")
                onClicked: root.closeDetails()
            }
        }

        StatusBanner {
            Layout.fillWidth: true
            objectName: "membersActionError"
            visible: admin.actionError !== ""
            tone: "danger"
            glyph: "alert"
            text: admin.actionError
            actionText: qsTr("Dismiss")
            onAction: admin.clearActionError()
        }
        StatusBanner {
            Layout.fillWidth: true
            objectName: "membersLoadError"
            visible: admin.state === "error" && admin.actionError === ""
            tone: "warning"
            glyph: "wifi-off"
            text: admin.errorText
            actionText: qsTr("Try again")
            onAction: root.retry()
        }
        StatusBanner {
            Layout.fillWidth: true
            objectName: "membersNotOwner"
            visible: admin.state === "notowner"
            tone: "warning"
            glyph: "lock"
            text: qsTr("Only the owner manages members")
            actionText: ""
        }
    }

    // ---- body ---------------------------------------------------------------------------------
    C.ScrollView {
        id: scroll
        anchors { top: header.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
        visible: admin.state === "ready"
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.ScrollBar.horizontal.interactive: Look.phoneRoom(Window.width) ? false : undefined
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            id: body
            width: parent.width
            spacing: Look.space2

            // Desktop: the chosen member's details beside the list. Loaded from its own file by relative
            // source (a QML import would need a module qmldir for this folder).
            Loader {
                id: details
                visible: root.detailsOpen && !root.narrow
                source: root.detailsOpen ? "MemberDetails.qml" : ""
                onLoaded: root.bindDetails(item, false)
                onItemChanged: if (item) item.memberId = root.chosenId
                Layout.fillWidth: true
                Layout.maximumWidth: 520
                Layout.fillHeight: true
                Layout.topMargin: Look.space2
            }

            ColumnLayout {
                id: listColumn
                visible: !root.detailsOpen || root.narrow
                Layout.fillWidth: true
                spacing: Look.space1

                // The picker: the tab's way to say which member the details are for. MembersList.qml's rows
                // are not clickable for this (no selection hook), so this list uses the shared ListRow.
                ColumnLayout {
                    id: picker
                    visible: root.view === "list"
                    Layout.fillWidth: true
                    spacing: Look.space1

                    RowLayout {
                        id: section
                        Layout.fillWidth: true
                        Layout.leftMargin: Look.space4
                        Layout.rightMargin: Look.space4
                        Layout.topMargin: Look.space3
                        Layout.bottomMargin: Look.space1
                        spacing: Look.space2
                        TaosText {
                            text: qsTr("Choose a member for details")
                            font.pixelSize: Look.small
                            font.weight: Font.DemiBold
                            color: Look.textSecondary
                            Accessible.role: Accessible.Heading
                            Accessible.name: qsTr("Choose a member for details")
                        }
                        TaosText {
                            text: admin.memberCount()
                            font.pixelSize: Look.small
                            color: Look.textTertiary
                            tabular: true
                        }
                        Item { Layout.fillWidth: true }
                    }

                    Repeater {
                        model: admin.members
                        delegate: ListRow {
                            required property var modelData
                            objectName: "member-pick-" + modelData.id
                            Layout.fillWidth: true
                            Layout.leftMargin: Look.space2
                            Layout.rightMargin: Look.space2
                            clickable: true
                            glyph: modelData.glyph
                            tone: modelData.lead ? "accent" : "neutral"
                            title: modelData.name
                            subtitle: [modelData.handle, modelData.kindText].filter(s => s !== "").join("  ·  ")
                            detail: modelData.lead ? qsTr("Project lead") : ""
                            onClicked: root.openDetails(modelData.id)
                            trailing: Component {
                                RowLayout {
                                    spacing: Look.space2
                                    TaosButton {
                                        objectName: "lead-" + picker.modelData.id
                                        visible: admin.member(picker.modelData.id).lead !== true
                                        text: qsTr("Lead")
                                        glyph: "star"
                                        variant: "ghost"
                                        compact: root.narrow
                                        implicitWidth: root.narrow ? 44 : implicitWidth
                                        implicitHeight: root.narrow ? 44 : implicitHeight
                                        accessibleName: qsTr("Make %1 the project lead").arg(picker.modelData.name)
                                        onClicked: admin.setLead(picker.modelData.id)
                                    }
                                    TaosButton {
                                        objectName: "clearlead-" + picker.modelData.id
                                        visible: admin.member(picker.modelData.id).lead === true
                                        text: qsTr("Clear lead")
                                        glyph: "close"
                                        variant: "ghost"
                                        compact: root.narrow
                                        implicitWidth: root.narrow ? 44 : implicitWidth
                                        implicitHeight: root.narrow ? 44 : implicitHeight
                                        accessibleName: qsTr("Clear the project lead")
                                        onClicked: admin.clearLead()
                                    }
                                }
                            }
                        }
                    }

                    TaosText {
                        visible: admin.memberCount() === 0
                        Layout.fillWidth: true
                        Layout.margins: Look.space4
                        wrapMode: Text.Wrap
                        color: Look.textSecondary
                        font.pixelSize: Look.body
                        text: qsTr("No one is on this project yet. Invite an agent to start.")
                    }
                }

                // The existing list and invite flow, reused as it is. It is a file in the app root
                // (../MembersList.qml), so it is loaded by relative source here, the way the tab would
                // load any file the app carries outside its own folder.
                Loader {
                    id: membersListLoader
                    source: "../MembersList.qml"
                    onLoaded: {
                        if (item) {
                            item.engine = members
                            item.sheet = root.narrow
                        }
                    }
                    Layout.fillWidth: true
                }
            }
        }
    }

    // Phone: the details open as a page over the list, with Back, and the list is not shown behind it.
    ColumnLayout {
        id: phonePage
        anchors {
            top: header.bottom
            bottom: parent.bottom
            left: parent.left
            right: parent.right
            margins: root.narrow ? Look.space3 : 0
        }
        visible: root.narrow && root.detailsOpen
        spacing: Look.space2

        TaosButton {
            objectName: "membersPhoneBack"
            glyph: "arrow-left"
            variant: "ghost"
            accessibleName: qsTr("Back to the members list")
            onClicked: root.closeDetails()
        }
        Loader {
            id: phoneDetails
            source: root.detailsOpen ? "MemberDetails.qml" : ""
            onLoaded: root.bindDetails(item, true)
            onItemChanged: if (item && root.chosenId !== "") item.memberId = root.chosenId
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }

    // ---- keyboard ------------------------------------------------------------------------------
    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Escape && root.view === "details") {
            root.closeDetails();
            event.accepted = true;
        }
    }

    Accessible.role: Accessible.MainRegion
    Accessible.name: qsTr("Project members")
}