// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0
import "."

// The project's people and agents with their lead, names and canvas rights. A wide window shows the list and the
// chosen member side by side; a phone opens the member as its own page with Back. Invites and removals are in the
// Members dialog, which the Members button above the tabs opens.
FocusScope {
    id: root
    property var context
    property var board
    property bool narrow: false
    property bool mid: false
    property bool active: false
    property var startupArgs: []

    objectName: "membersTab"

    property string chosenId: ""    // the member whose details are shown; empty means none
    readonly property bool detailsOpen: root.chosenId !== ""
    readonly property bool ready: admin.state === "ready"

    MembersAdmin {
        id: admin
        objectName: "membersAdmin"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
        onProjectIdChanged: root.chosenId = ""
        onMembersChanged: if (root.chosenId !== "" && admin.member(root.chosenId).id === "") root.chosenId = ""
    }
    StableModel { id: people; source: admin.members }

    function openDetails(id) {
        root.chosenId = id
        Qt.callLater(root.narrow ? back.forceActiveFocus : details.focusStart)
    }
    function closeDetails() {
        const at = people.value.findIndex(m => m.id === root.chosenId)
        root.chosenId = ""
        const row = list.itemAtIndex(at)
        if (row)
            row.forceActiveFocus(Qt.BacktabFocusReason)
    }

    Keys.onEscapePressed: (event) => {
        if (root.detailsOpen)
            root.closeDetails()
        else
            event.accepted = false
    }

    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Project members")

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.narrow ? Look.space4 : Look.space6
        spacing: Look.space3

        TaosButton {
            id: back
            objectName: "membersPhoneBack"
            visible: root.narrow && root.detailsOpen
            glyph: "arrow-left"
            text: qsTr("Back")
            accessibleName: qsTr("Back to the members list")
            implicitHeight: Look.minHit
            onClicked: root.closeDetails()
        }
        TaosText {
            visible: !(root.narrow && root.detailsOpen)
            text: qsTr("Members")
            font.pixelSize: Look.pageTitle
            font.weight: Font.DemiBold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        // not a StatusBanner: that one has a single line, and the reason must be readable on a phone
        Rectangle {
            id: refusal
            objectName: "membersActionError"
            property string text: admin.actionError
            Layout.fillWidth: true
            visible: text !== ""
            implicitHeight: refusalRow.implicitHeight + 2 * Look.space2
            radius: Look.radiusControl
            color: Look.tint(Look.tone("danger"), 0.12)
            border.width: 1
            border.color: Look.tint(Look.tone("danger"), 0.30)
            Accessible.role: Accessible.StaticText
            Accessible.name: text
            onTextChanged: if (text !== "") Accessible.announce(text, Accessible.Assertive)
            RowLayout {
                id: refusalRow
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                          leftMargin: Look.space3; rightMargin: Look.space2 }
                spacing: Look.space2
                Glyph { name: "alert"; size: 15; stroke: 1.9; color: Look.tone("danger") }
                TaosText {
                    Layout.fillWidth: true
                    text: refusal.text
                    wrapMode: Text.Wrap
                    font.pixelSize: Look.body
                }
                TaosButton {
                    text: qsTr("Dismiss")
                    variant: "ghost"
                    implicitHeight: root.narrow ? Look.minHit : 26
                    onClicked: admin.clearActionError()
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ColumnLayout {
                objectName: "membersLoading"
                anchors { left: parent.left; right: parent.right; top: parent.top }
                visible: admin.state === "loading"
                spacing: Look.space3
                Accessible.role: Accessible.ProgressBar
                Accessible.name: qsTr("Loading the members")
                Repeater {
                    model: 4
                    RowLayout {
                        spacing: Look.space3
                        Skeleton { implicitWidth: 36; implicitHeight: 36 }
                        ColumnLayout {
                            spacing: Look.space2
                            Skeleton { implicitWidth: 160; implicitHeight: 12 }
                            Skeleton { implicitWidth: 220; implicitHeight: 10 }
                        }
                    }
                }
            }
            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width, 360)
                visible: admin.state === "error"
                spacing: Look.space3
                EmptyState {
                    Layout.fillWidth: true
                    glyph: "wifi-off"
                    tone: "warning"
                    title: qsTr("Members could not be loaded")
                    detail: admin.errorText
                }
                TaosButton {
                    objectName: "membersRetry"
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("Try again")
                    onClicked: admin.refresh()
                }
            }
            EmptyState {
                objectName: "membersNotOwner"
                anchors.centerIn: parent
                width: Math.min(parent.width, 360)
                visible: admin.state === "notowner"
                glyph: "lock"
                title: qsTr("Only the owner manages members")
                detail: qsTr("The people and agents of this project are open to its owner and to admins.")
            }

            RowLayout {
                anchors.fill: parent
                visible: root.ready
                spacing: Look.space4

                Rectangle {
                    Layout.fillHeight: true
                    Layout.fillWidth: root.narrow
                    Layout.preferredWidth: root.narrow ? -1 : (root.mid ? 320 : 400)
                    visible: !(root.narrow && root.detailsOpen)
                    radius: root.narrow ? 0 : Look.radiusCard
                    color: root.narrow ? "transparent" : Look.card
                    border.width: root.narrow ? 0 : 1
                    border.color: Look.hairline

                    ListView {
                        id: list
                        objectName: "membersList"
                        anchors.fill: parent
                        anchors.margins: root.narrow ? 0 : Look.space2
                        clip: true
                        model: people.value
                        spacing: Look.space1
                        Accessible.role: Accessible.List
                        Accessible.name: qsTr("People and agents")
                        C.ScrollBar.vertical: C.ScrollBar { interactive: !Look.phoneRoom(Window.width) }

                        delegate: ListRow {
                            id: row
                            required property var modelData
                            required property int index
                            objectName: "member-pick-" + modelData.id
                            width: ListView.view ? ListView.view.width : implicitWidth
                            selected: !root.narrow && root.chosenId === modelData.id
                            glyph: modelData.glyph
                            tone: modelData.lead ? "accent" : "neutral"
                            title: modelData.name
                            // a phone or mid-width row has room for one of the two; a name that is the handle is not said twice
                            readonly property string handle: modelData.handle === modelData.name ? "" : modelData.handle
                            subtitle: root.narrow || root.mid ? (handle || modelData.kindText)
                                                  : [handle, modelData.kindText].filter(s => s !== "").join("  ·  ")
                            detail: modelData.lead ? qsTr("Project lead") : ""
                            onClicked: root.openDetails(modelData.id)
                            function step(by) {
                                const next = list.itemAtIndex(index + by)
                                if (next)
                                    next.forceActiveFocus(by > 0 ? Qt.TabFocusReason : Qt.BacktabFocusReason)
                            }
                            Keys.onUpPressed: step(-1)
                            Keys.onDownPressed: step(1)
                            trailing: Component {
                                TaosButton {
                                    objectName: (row.modelData.lead ? "clearlead-" : "lead-") + row.modelData.id
                                    text: row.modelData.lead ? qsTr("Clear lead") : qsTr("Make lead")
                                    variant: "ghost"
                                    compact: !root.narrow
                                    implicitHeight: root.narrow ? Look.minHit : 26
                                    accessibleName: row.modelData.lead ? qsTr("Clear the project lead")
                                                                       : qsTr("Make %1 the project lead").arg(row.modelData.name)
                                    onClicked: row.modelData.lead ? admin.clearLead() : admin.setLead(row.modelData.id)
                                }
                            }
                        }
                    }
                    EmptyState {
                        anchors.centerIn: parent
                        width: Math.min(parent.width - 2 * Look.space4, 320)
                        visible: list.count === 0
                        glyph: "users"
                        title: qsTr("No one is on this project")
                        detail: qsTr("Use Members above the tabs to invite an agent.")
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: !root.narrow || root.detailsOpen

                    EmptyState {
                        anchors.centerIn: parent
                        width: Math.min(parent.width, 320)
                        visible: !root.detailsOpen
                        glyph: "user"
                        title: qsTr("Select a member")
                        detail: qsTr("Choose someone in the list to see and change their settings.")
                    }
                    MemberDetails {
                        id: details
                        anchors.fill: parent
                        visible: root.detailsOpen
                        admin: admin
                        memberId: root.chosenId
                        narrow: root.narrow
                        onClose: root.closeDetails()
                    }
                }
            }
        }
    }
}
