// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// "Invite an agent": where the agent runs, the name it should take, how long the link works and whether it
// joins at once or waits for you. Creating it asks the controller for a link and a PIN.
Item {
    id: root
    required property var engine
    implicitHeight: body.implicitHeight
    signal cancel()
    function create() {
        root.engine.mint(kind.currentId, parseInt(expiry.currentId), approval.currentId, labelField.text)
    }

    C.ScrollView {
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.ScrollBar.horizontal.interactive: Look.phoneRoom(Window.width) ? false : undefined
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            id: body
            width: parent.width
            spacing: Look.space2

            TaosText {
                Layout.fillWidth: true; Layout.margins: Look.space4; Layout.bottomMargin: Look.space2
                wrapMode: Text.Wrap; color: Look.textSecondary; font.pixelSize: Look.body
                text: qsTr("You get a link and a PIN to give to an agent. When it uses them it joins this project as a member.")
            }

            Field {
                title: qsTr("Where the agent runs")
                hint: kind.currentId === "cloud_agent"
                      ? qsTr("It reaches this taOS over the internet through taOSgo.")
                      : qsTr("It reaches this taOS over your home network or your mesh.")
                Segmented {
                    id: kind
                    objectName: "inviteKind"
                    Layout.fillWidth: true
                    accessibleName: qsTr("Where the agent runs")
                    currentId: "agent"
                    onActivated: root.engine.dismissMinted()   // a refusal is about the old choice
                    model: [{id: "agent", text: qsTr("On my network"), glyph: "home"}, {id: "cloud_agent", text: qsTr("In the cloud"), glyph: "globe"}]
                }
            }
            Field {
                title: qsTr("Name for the agent")
                hint: qsTr("Optional. The agent adds it to its handle when it joins, so you can tell agents apart.")
                TaosField {
                    id: labelField
                    objectName: "inviteLabel"
                    Layout.fillWidth: true
                    placeholderText: qsTr("For example, muse")
                    accessibleName: qsTr("Name for the agent")
                    maximumLength: 32
                    onAccepted: root.create()
                }
            }
            Field {
                title: qsTr("The link works for")
                Segmented {
                    id: expiry
                    objectName: "inviteExpiry"
                    Layout.fillWidth: true
                    accessibleName: qsTr("The link works for")
                    currentId: "3600"
                    model: [{id: "3600", text: qsTr("1 hour")}, {id: "28800", text: qsTr("8 hours")}, {id: "86400", text: qsTr("24 hours")}]
                }
            }
            Field {
                title: qsTr("When it joins")
                hint: approval.currentId === "manual"
                      ? qsTr("It waits until you let it in from Decisions.")
                      : qsTr("It becomes a member as soon as it uses the PIN.")
                Segmented {
                    id: approval
                    objectName: "inviteApproval"
                    Layout.fillWidth: true
                    accessibleName: qsTr("When it joins")
                    currentId: "auto"
                    model: [{id: "auto", text: qsTr("Let it in")}, {id: "manual", text: qsTr("Ask me first")}]
                }
            }
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4; Layout.topMargin: Look.space1
                spacing: Look.space2
                Glyph { name: "shield"; size: 14; stroke: 1.9; color: Look.textTertiary; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
                TaosText {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.textTertiary; font.pixelSize: Look.small
                    text: qsTr("It can read and work on this project's cards, see and draw on its canvas, and read its files. Nothing else.")
                }
            }
            RowLayout {
                objectName: "mintErrorRow"
                visible: root.engine.mintError !== ""
                Layout.fillWidth: true; Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4; Layout.topMargin: Look.space2
                spacing: Look.space2
                Glyph { name: "alert"; size: 15; stroke: 1.9; color: Look.danger; Layout.alignment: Qt.AlignTop; Layout.topMargin: 1 }
                TaosText {
                    objectName: "mintError"
                    Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.danger; font.pixelSize: Look.body
                    text: root.engine.mintError
                    Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
                }
            }
            RowLayout {
                Layout.fillWidth: true; Layout.margins: Look.space4; Layout.topMargin: Look.space3
                spacing: Look.space2
                Item { Layout.fillWidth: true }
                TaosButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: root.cancel() }
                TaosButton {
                    objectName: "mintInvite"
                    text: root.engine.minting ? qsTr("Creating") : qsTr("Create invite")
                    variant: "primary"
                    enabled: !root.engine.minting
                    onClicked: root.create()
                }
            }
        }
    }

    // A labelled group: a title, the control, a line of help under it.
    component Field: ColumnLayout {
        property string title: ""
        property string hint: ""
        default property alias content: slot.data
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4; Layout.bottomMargin: Look.space2
        spacing: Look.space1 + 2
        TaosText { text: parent.title; font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary }
        ColumnLayout { id: slot; Layout.fillWidth: true; spacing: 0 }
        TaosText { visible: parent.hint !== ""; text: parent.hint; Layout.fillWidth: true; wrapMode: Text.Wrap
                   font.pixelSize: Look.small; color: Look.textTertiary }
    }
}
