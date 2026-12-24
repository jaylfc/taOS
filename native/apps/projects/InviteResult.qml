// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The invite just made: the link and the PIN to give to the agent, each with Copy, and the whole instruction
// to paste in one go. The controller never shows the PIN again, so this view says so.
Item {
    id: root
    required property var engine
    implicitHeight: body.implicitHeight
    signal done()
    readonly property var minted: engine.minted

    C.ScrollView {
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.ScrollBar.horizontal.interactive: Look.phoneRoom(Window.width) ? false : undefined
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            id: body
            width: parent.width
            spacing: Look.space4

            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4; Layout.topMargin: Look.space4
                spacing: Look.space3
                Rectangle {
                    implicitWidth: 40; implicitHeight: 40; radius: 20
                    color: Look.tint(Look.success, 0.14)
                    border.width: 1; border.color: Look.tint(Look.success, 0.30)
                    Glyph { anchors.centerIn: parent; name: "check"; size: 20; stroke: 2.2; color: Look.success }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText { text: qsTr("Give these to your agent"); font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold
                               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
                    TaosText {
                        Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.textSecondary; font.pixelSize: Look.body
                        text: qsTr("The PIN is shown only now. Copy it before you close this.")
                    }
                }
            }

            // the active controller is this computer's loopback address: say so where it wraps on a phone too
            Rectangle {
                objectName: "inviteLinkLocal"
                visible: root.engine.linkIsLocal
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
                implicitHeight: warnRow.implicitHeight + Look.space3 * 2
                radius: Look.radiusControl
                color: Look.tint(Look.warning, 0.12)
                border.width: 1; border.color: Look.tint(Look.warning, 0.30)
                RowLayout {
                    id: warnRow
                    anchors { fill: parent; margins: Look.space3 }
                    spacing: Look.space2
                    Glyph { name: "alert"; size: 15; stroke: 1.9; color: Look.warning; Layout.alignment: Qt.AlignTop; Layout.topMargin: 1 }
                    TaosText {
                        Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.body
                        text: qsTr("This link uses this computer's own address, so an agent on another machine cannot open it. Give the agent this computer's network address in its place.")
                        Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
                    }
                }
            }

            CopyField {
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
                label: qsTr("Link")
                value: root.minted.link || ""
                mono: true
                valueName: "inviteLink"
                copyName: "copyLink"
                copyAccessibleName: qsTr("Copy the link")
            }
            CopyField {
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
                label: qsTr("PIN")
                value: root.minted.pin || ""
                big: true
                valueName: "invitePin"
                copyName: "copyPin"
                copyAccessibleName: qsTr("Copy the PIN")
            }
            CopyField {
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
                label: qsTr("Or paste this whole message to your agent")
                value: root.minted.instruction || ""
                wrap: true
                valueName: "inviteInstruction"
                copyName: "copyInstruction"
                copyAccessibleName: qsTr("Copy the message for the agent")
            }

            TaosText {
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4
                wrapMode: Text.Wrap; color: Look.textTertiary; font.pixelSize: Look.small
                text: [root.minted.kindText || "", root.minted.expiresText || "",
                       root.minted.approval === "manual" ? qsTr("you let it in from Decisions") : qsTr("it joins as soon as it uses the PIN")]
                      .filter(s => s !== "").join("  ·  ")
            }

            RowLayout {
                Layout.fillWidth: true; Layout.margins: Look.space4; Layout.topMargin: 0
                Item { Layout.fillWidth: true }
                TaosButton { objectName: "inviteDone"; text: qsTr("Done"); variant: "primary"; onClicked: root.done() }
            }
        }
    }
}
