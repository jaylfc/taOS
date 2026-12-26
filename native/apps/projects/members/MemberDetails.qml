// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0

// Details for one chosen member: the lead, the name and handle, the framework chip for an agent, rename
// by canonical id (agents only), and the canvas read/edit rights (agents only, and editing without seeing
// is not offered). People have none of the agent controls. On desktop this sits beside the list; on a
// phone it is the page. A refused action shows the controller's words and reads back what the controller
// holds, so the page never keeps a change it did not make.
Item {
    id: root
    objectName: "memberDetails"

    property var admin       // MembersAdmin
    property string memberId: ""
    property bool narrow: false
    property bool mid: false

    readonly property var member: admin.member(memberId)
    readonly property bool isAgent: member.kind !== "person" && member.kind !== ""
    readonly property bool isPerson: member.kind === "person"
    readonly property bool canRename: admin.canRename(memberId)
    readonly property bool canRead: admin.agentCanReadCanvas(memberId)
    readonly property bool canEdit: admin.agentCanEditCanvas(memberId)
    readonly property bool framework: admin.frameworkLabel(member.framework)

    signal close()

    // ---- layout: a single column so the header and the body share one margin scale ------------------
    ColumnLayout {
        id: column
        anchors { fill: parent; margins: Look.space4 }
        spacing: Look.space3

        // ---- header: lead glyph and word, framework chip, rename button ----------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            TaosButton {
                visible: member.lead
                glyph: "star"
                variant: "accent"
                compact: true
                accessibleName: qsTr("Project lead")
            }
            TaosText {
                visible: member.lead
                text: qsTr("Lead")
                font.pixelSize: Look.bodyMedium
                font.weight: Font.DemiBold
                color: Look.textAccent
            }
            Item { Layout.fillWidth: true }

            Chip {
                objectName: "frameworkChip"
                visible: root.isAgent && member.framework !== ""
                text: root.framework
            }

            TaosButton {
                visible: root.canRename
                objectName: "renameAgent"
                glyph: "edit"
                variant: "ghost"
                compact: true
                accessibleName: qsTr("Rename agent %1").arg(member.name)
                onClicked: renameField.forceActiveFocus()
            }
        }

        // ---- who this is ---------------------------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            Rectangle {
            width: 48; height: 48; radius: Look.radiusCard - 4
            color: Look.field
            border.width: 1; border.color: Look.hairline
            Glyph {
                anchors.centerIn: parent
                name: member.glyph || "user"
                size: 26
                stroke: 1.8
                color: Look.textSecondary
            }
        }
            ColumnLayout {
                spacing: 2
                TaosText {
                    text: member.name
                    font.pixelSize: Look.heading
                    font.weight: Font.DemiBold
                    Accessible.role: Accessible.Heading
                    Accessible.name: member.name
                }
                TaosText {
                    visible: member.handle !== ""
                    text: member.handle
                    color: Look.textSecondary
                    font.pixelSize: Look.body
                }
            }
            Item { Layout.fillWidth: true }
        }

        TaosText {
            text: member.kindText + (member.statusText !== "" ? "  ·  " + member.statusText : "")
            color: Look.textSecondary
            font.pixelSize: Look.body
        }

        // ---- rename (agents only, by canonical id) ----------------------------------------------
        ColumnLayout {
            id: renameBox
            visible: root.canRename
            Layout.fillWidth: true
            spacing: Look.space2

            TaosText {
                text: qsTr("Display name")
                font.pixelSize: Look.small
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }
            RowLayout {
                spacing: Look.space2
                TaosField {
                    id: renameField
                    objectName: "renameField"
                    Layout.fillWidth: true
                    text: member.displayName !== "" ? member.displayName : member.name
                    placeholderText: qsTr("Display name")
                    onAccepted: commitRename()
                }
                TaosButton {
                    objectName: "renameSave"
                    text: qsTr("Save")
                    variant: "primary"
                    onClicked: commitRename()
                }
                TaosButton {
                    objectName: "renameCancel"
                    text: qsTr("Cancel")
                    variant: "ghost"
                    onClicked: renameField.active = false
                }
            }
            TaosText {
                visible: root.canRename && member.canonicalId === ""
                text: qsTr("This member is not in the registry, so it cannot be renamed here.")
                color: Look.textTertiary
                font.pixelSize: Look.small
                wrapMode: Text.Wrap
            }
        }

        // ---- canvas rights (agents only) ----------------------------------------------------------
        ColumnLayout {
            id: canvasBox
            visible: root.isAgent
            Layout.fillWidth: true
            spacing: Look.space2

            TaosText {
                text: qsTr("Canvas")
                font.pixelSize: Look.small
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }
            TaosCheck {
                objectName: "canvasReadCheck"
                text: qsTr("Can read the canvas")
                checked: root.canRead
                onToggled: (on) => {
                    root.setCanvas(on, root.canEdit);
                    if (!on) root.setCanvas(false, false);
                }
            }
            TaosCheck {
                objectName: "canvasEditCheck"
                text: qsTr("Can edit the canvas")
                checked: root.canEdit
                // Editing without seeing is not offered: the box is off and cannot be turned on while the
                // member cannot read, and the engine ignores such a call anyway.
                enabled: root.canRead
                onToggled: (on) => root.setCanvas(root.canRead, on)
            }
            TaosText {
                visible: root.isAgent && !root.canRead
                text: qsTr("Allow reading the canvas first: a member cannot edit it without seeing it.")
                color: Look.textTertiary
                font.pixelSize: Look.small
                wrapMode: Text.Wrap
            }
        }

        // ---- people: no agent controls -----------------------------------------------------------
        TaosText {
            visible: root.isPerson
            Layout.fillWidth: true
            text: qsTr("This is a person. People have no rename, canvas or framework controls.")
            color: Look.textTertiary
            font.pixelSize: Look.small
            wrapMode: Text.Wrap
        }
    }

    function setCanvas(canRead, canEdit) {
        admin.setCanvasPermissions(root.memberId, canRead, canEdit)
    }

    function commitRename() {
        const canonical = member.canonicalId
        const name = renameField.text.trim()
        if (canonical === "" || name === "" || name === (member.displayName !== "" ? member.displayName : member.name))
            return
        root.admin.renameAgent(canonical, name)
    }
}