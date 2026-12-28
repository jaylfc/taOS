// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0

// One member: who it is, and for an agent its name (changed by canonical id) and canvas rights. People have none
// of the agent controls. Every control shows what the controller holds: a refused change changes nothing here.
Item {
    id: root
    objectName: "memberDetails"

    required property var admin     // MembersAdmin
    property string memberId: ""
    property bool narrow: false

    // reading admin.members makes this follow every reload
    readonly property var member: (root.admin.members, root.admin.member(root.memberId))
    readonly property bool isAgent: member.kind !== "person" && member.kind !== ""
    readonly property bool canRename: isAgent && member.canonicalId !== ""

    signal close()

    function focusStart() { closeButton.forceActiveFocus(Qt.TabFocusReason) }
    function resetName() { renameField.text = root.member.displayName }
    function commitRename() {
        const name = renameField.text.trim()
        if (name !== "" && name !== member.displayName)
            root.admin.renameAgent(member.canonicalId, name)
    }
    onMemberIdChanged: resetName()
    readonly property string heldName: member.displayName
    onHeldNameChanged: resetName()

    component Label: TaosText {
        font.pixelSize: Look.small
        font.weight: Font.DemiBold
        color: Look.textSecondary
    }
    component Grant: TaosCheck {
        property bool held: false
        checked: held
        nextCheckState: function() { return checkState }    // only the controller's answer ticks the box
        Layout.minimumHeight: root.narrow ? Look.minHit : 0
    }

    C.ScrollView {
        id: scroll
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            width: scroll.availableWidth
            spacing: Look.space4

            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space3
                Avatar { name: root.member.name; person: root.member.kind === "person"; size: 48 }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Look.space1
                    TaosText {
                        Layout.fillWidth: true
                        text: root.member.name
                        elide: Text.ElideRight
                        font.pixelSize: Look.heading
                        font.weight: Font.DemiBold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: [root.member.handle, root.member.kindText, root.member.statusText].filter(s => s !== "").join("  ·  ")
                        wrapMode: Text.Wrap
                        color: Look.textSecondary
                        font.pixelSize: Look.body
                    }
                }
                TaosButton {
                    objectName: "renameAgent"
                    visible: root.canRename
                    glyph: "pencil"
                    variant: "ghost"
                    accessibleName: qsTr("Rename agent %1").arg(root.member.name)
                    onClicked: renameField.forceActiveFocus()
                }
                TaosButton {
                    id: closeButton
                    objectName: "membersClose"
                    visible: !root.narrow
                    glyph: "x"
                    variant: "ghost"
                    accessibleName: qsTr("Close the details")
                    onClicked: root.close()
                }
            }

            RowLayout {
                visible: root.member.lead || frameworkChip.visible
                spacing: Look.space2
                Chip { visible: root.member.lead; text: qsTr("Project lead"); tone: "accent" }
                Chip {
                    id: frameworkChip
                    objectName: "frameworkChip"
                    visible: root.isAgent && root.member.framework !== ""
                    text: root.admin.frameworkLabel(root.member.framework)
                }
            }

            ColumnLayout {
                visible: root.canRename
                Layout.fillWidth: true
                spacing: Look.space2
                Label { text: qsTr("Display name") }
                TaosField {
                    id: renameField
                    objectName: "renameField"
                    Layout.fillWidth: true
                    Layout.maximumWidth: 420
                    implicitHeight: root.narrow ? Look.minHit : 32
                    accessibleName: qsTr("Display name")
                    placeholderText: root.member.name
                    onAccepted: root.commitRename()
                }
                RowLayout {
                    visible: renameField.text.trim() !== root.member.displayName
                    spacing: Look.space2
                    TaosButton {
                        objectName: "renameSave"
                        text: qsTr("Save")
                        variant: "primary"
                        enabled: renameField.text.trim() !== ""
                        implicitHeight: root.narrow ? Look.minHit : 34
                        onClicked: root.commitRename()
                    }
                    TaosButton {
                        objectName: "renameCancel"
                        text: qsTr("Cancel")
                        implicitHeight: root.narrow ? Look.minHit : 34
                        onClicked: root.resetName()
                    }
                }
            }
            TaosText {
                visible: root.isAgent && !root.canRename
                Layout.fillWidth: true
                text: qsTr("This agent is not in the registry, so it cannot be renamed here.")
                wrapMode: Text.Wrap
                color: Look.textSecondary
                font.pixelSize: Look.small
            }

            ColumnLayout {
                visible: root.isAgent
                Layout.fillWidth: true
                spacing: Look.space2
                Label { text: qsTr("Canvas") }
                Grant {
                    objectName: "canvasReadCheck"
                    text: qsTr("Can read the canvas")
                    held: root.member.canReadCanvas
                    // taking the reading away takes the editing with it
                    onClicked: root.admin.setCanvasPermissions(root.memberId, !held, !held && root.member.canEditCanvas)
                }
                Grant {
                    objectName: "canvasEditCheck"
                    text: qsTr("Can edit the canvas")
                    held: root.member.canEditCanvas
                    enabled: root.member.canReadCanvas
                    onClicked: root.admin.setCanvasPermissions(root.memberId, root.member.canReadCanvas, !held)
                }
                TaosText {
                    visible: !root.member.canReadCanvas
                    Layout.fillWidth: true
                    text: qsTr("Editing needs reading: allow that first.")
                    wrapMode: Text.Wrap
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                }
            }

            TaosText {
                visible: root.member.kind === "person"
                Layout.fillWidth: true
                text: qsTr("Names and canvas rights are settings of agents. A person has none here.")
                wrapMode: Text.Wrap
                color: Look.textSecondary
                font.pixelSize: Look.body
            }
        }
    }
}
