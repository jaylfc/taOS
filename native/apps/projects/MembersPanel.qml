// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0

// The project's members and its open agent invites, and "Invite an agent". A dialog on a desktop, a sheet on
// a phone. Only the project's owner and admins may see members or invite (the controller's rule); anyone
// else is told so. The PIN of a new invite lives only in the result view and is dropped when it closes.
C.Popup {
    id: root
    property bool sheet: false
    property string projectId: ""
    property string projectName: ""
    property string view: "list"   // list | invite | minted
    objectName: "membersPanel"
    modal: true
    dim: true
    focus: true
    padding: 0
    width: sheet && parent ? parent.width : Math.min(600, parent ? parent.width - 48 : 600)
    // a dialog is as tall as what it shows (up to most of the window); a sheet takes the phone
    height: !parent ? 600 : sheet ? parent.height * 0.94
                               : Math.min(parent.height * 0.86, 760, Math.max(380, contentItem.implicitHeight))
    x: sheet ? 0 : (parent ? (parent.width - width) / 2 : 0)
    // a dialog hangs from a fixed top, so a list that grows grows downward and nothing moves under the pointer
    y: sheet && parent ? parent.height - height : (parent ? Math.max(24, Math.round(parent.height * 0.08)) : 0)
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle { radius: root.sheet ? 16 : Look.radiusCard; color: Look.ground; border.width: 1; border.color: Look.hairline }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base; easing.type: Look.ease } }
    onAboutToShow: { view = "list"; members.refresh() }
    onClosed: { members.dismissMinted(); members.clearActionError(); view = "list" }

    MembersEngine {
        id: members
        objectName: "membersEngine"
        projectId: root.projectId
        onMintedChanged: if (root.visible && Object.keys(minted).length > 0) root.view = "minted"
        // the board moved to another project under the open panel: its list, never the old project's form or invite
        onProjectIdChanged: if (root.visible) { root.view = "list"; refresh() }
    }

    contentItem: ColumnLayout {
        spacing: 0
        // ---- header -------------------------------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: Look.space4
            Layout.bottomMargin: Look.space3
            spacing: Look.space2
            TaosButton {
                visible: root.view === "invite"
                glyph: "arrow-left"; variant: "ghost"; compact: true
                accessibleName: qsTr("Back to members")
                onClicked: root.view = "list"
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                TaosText {
                    text: root.view === "list" ? qsTr("Members") : root.view === "invite" ? qsTr("Invite an agent") : qsTr("Invite ready")
                    font.pixelSize: Look.heading; font.weight: Font.DemiBold
                    Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                }
                TaosText { text: root.projectName; visible: text !== ""; color: Look.textSecondary; font.pixelSize: Look.body
                           elide: Text.ElideRight; Layout.fillWidth: true }
            }
            TaosButton {
                objectName: "inviteAgentButton"
                visible: root.view === "list" && members.canManage && members.state === "ready"
                text: root.sheet ? qsTr("Invite") : qsTr("Invite an agent")
                glyph: "plus"
                variant: "primary"
                onClicked: root.view = "invite"
            }
            TaosButton { glyph: "x"; variant: "ghost"; compact: true; accessibleName: qsTr("Close"); onClicked: root.close() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Look.hairline }
        StatusBanner {
            Layout.fillWidth: true
            objectName: "membersActionError"
            tone: "danger"; glyph: "alert"
            text: members.actionError
            actionText: qsTr("Dismiss")
            onAction: members.clearActionError()
        }

        // ---- body ---------------------------------------------------------------------------------
        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            sourceComponent: root.view === "invite" ? inviteView : root.view === "minted" ? mintedView : listView
        }
    }

    Component {
        id: listView
        MembersList { engine: members; sheet: root.sheet }
    }
    Component {
        id: inviteView
        InviteForm { engine: members; onCancel: root.view = "list" }
    }
    Component {
        id: mintedView
        InviteResult { engine: members; onDone: { members.dismissMinted(); root.view = "list" } }
    }
}
