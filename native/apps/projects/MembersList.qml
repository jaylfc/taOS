// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The members of the project (people and agents: name, handle, kind, status) and its open invites. Removing
// a member asks first, in the row; revoking an invite does not (a new one is a click away).
Item {
    id: root
    required property var engine
    property bool sheet: false
    property string confirming: ""
    implicitHeight: root.engine.state === "ready" ? list.implicitHeight + Look.space2 : 300

    // loading: rows shaped like members
    ColumnLayout {
        anchors { fill: parent; margins: Look.space4 }
        visible: root.engine.state === "loading"
        spacing: Look.space3
        Repeater {
            model: 4
            RowLayout {
                spacing: Look.space3
                Skeleton { implicitWidth: 36; implicitHeight: 36 }
                ColumnLayout {
                    spacing: 6
                    Skeleton { implicitWidth: 160; implicitHeight: 12 }
                    Skeleton { implicitWidth: 220; implicitHeight: 10 }
                }
            }
        }
        Item { Layout.fillHeight: true }
    }

    EmptyState {
        objectName: "membersNotOwner"
        anchors.centerIn: parent
        width: Math.min(parent.width - Look.space6, 360)
        visible: root.engine.state === "notowner"
        glyph: "lock"
        title: qsTr("Only the owner manages members")
        detail: qsTr("The people and agents on this project, and its invites, are open to the project's owner and to admins.")
    }
    ColumnLayout {
        anchors.centerIn: parent
        visible: root.engine.state === "error"
        spacing: Look.space3
        EmptyState { glyph: "wifi-off"; tone: "warning"; title: qsTr("Members could not be loaded"); detail: root.engine.errorText }
        TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); onClicked: root.engine.refresh() }
    }

    C.ScrollView {
        C.ScrollBar.vertical.interactive: Look.isCompact(Window.width) ? false : undefined
        C.ScrollBar.horizontal.interactive: Look.isCompact(Window.width) ? false : undefined
        anchors.fill: parent
        visible: root.engine.state === "ready"
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            id: list
            width: parent.width
            spacing: Look.space1

            SectionLabel { text: qsTr("People and agents"); count: root.engine.members.length }
            Repeater {
                model: root.engine.members
                delegate: ListRow {
                    id: mrow
                    required property var modelData
                    objectName: "member-" + modelData.id
                    Layout.fillWidth: true
                    Layout.leftMargin: Look.space2; Layout.rightMargin: Look.space2
                    clickable: false
                    glyph: modelData.glyph
                    tone: modelData.lead ? "accent" : "neutral"
                    title: modelData.name
                    subtitle: [modelData.handle, modelData.kindText].filter(s => s !== "").join("  ·  ")
                    detail: modelData.lead ? qsTr("Project lead") : ""
                    trailing: Component {
                        RowLayout {
                            spacing: Look.space2
                            Chip {
                                objectName: "status-" + mrow.modelData.id
                                visible: mrow.modelData.statusText !== "" && root.confirming !== mrow.modelData.id
                                text: mrow.modelData.statusText
                                tone: mrow.modelData.statusTone
                            }
                            TaosButton {
                                objectName: "remove-" + mrow.modelData.id
                                visible: root.engine.canManage && root.confirming !== mrow.modelData.id
                                glyph: "trash"; variant: "ghost"; compact: !root.sheet
                                implicitWidth: root.sheet ? 44 : 30; implicitHeight: root.sheet ? 44 : 26
                                accessibleName: qsTr("Remove %1 from the project").arg(mrow.modelData.name)
                                onClicked: root.confirming = mrow.modelData.id
                            }
                            TaosButton {
                                visible: root.confirming === mrow.modelData.id
                                text: qsTr("Cancel"); variant: "ghost"; compact: !root.sheet
                                onClicked: root.confirming = ""
                            }
                            TaosButton {
                                objectName: "confirmRemove-" + mrow.modelData.id
                                visible: root.confirming === mrow.modelData.id
                                text: qsTr("Remove"); variant: "danger"; compact: !root.sheet
                                accessibleName: qsTr("Remove %1, yes").arg(mrow.modelData.name)
                                onClicked: { root.confirming = ""; root.engine.removeMember(mrow.modelData.id) }
                            }
                        }
                    }
                }
            }
            TaosText {
                visible: root.engine.members.length === 0
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
                wrapMode: Text.Wrap; color: Look.textSecondary; font.pixelSize: Look.body
                text: qsTr("No one is on this project yet. Invite an agent to start.")
            }

            SectionLabel { text: qsTr("Open invites"); count: root.engine.invites.length; Layout.topMargin: Look.space3 }
            Repeater {
                model: root.engine.invites
                delegate: ListRow {
                    id: irow
                    required property var modelData
                    objectName: "invite-" + modelData.id
                    Layout.fillWidth: true
                    Layout.leftMargin: Look.space2; Layout.rightMargin: Look.space2
                    clickable: false
                    glyph: modelData.kind === "cloud_agent" ? "globe" : "link"
                    title: qsTr("Invite %1").arg(modelData.shortId)
                    subtitle: modelData.kindText + "  ·  " + modelData.expiresText
                    trailing: Component {
                        TaosButton {
                            objectName: "revoke-" + irow.modelData.id
                            visible: root.engine.canManage && !irow.modelData.joining
                            text: qsTr("Revoke"); variant: "danger"; compact: !root.sheet
                            accessibleName: qsTr("Revoke invite %1").arg(irow.modelData.shortId)
                            onClicked: root.engine.revoke(irow.modelData.id)
                        }
                    }
                }
            }
            TaosText {
                visible: root.engine.invites.length === 0
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
                wrapMode: Text.Wrap; color: Look.textSecondary; font.pixelSize: Look.body
                text: qsTr("No open invites. An invite is a link and a PIN you give to an agent so it can join.")
            }
            TaosText {
                Layout.fillWidth: true; Layout.margins: Look.space4
                wrapMode: Text.Wrap; color: Look.textTertiary; font.pixelSize: Look.small
                text: qsTr("Agents that asked to join and wait for your answer are in Decisions.")
            }
        }
    }

    component SectionLabel: RowLayout {
        property alias text: lbl.text
        property int count: 0
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
        Layout.topMargin: Look.space3; Layout.bottomMargin: Look.space1
        spacing: Look.space2
        TaosText { id: lbl; font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary
                   Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
        TaosText { text: parent.count; font.pixelSize: Look.small; color: Look.textTertiary; tabular: true }
        Item { Layout.fillWidth: true }
    }
}
