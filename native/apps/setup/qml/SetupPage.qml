// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Style 1.0

// Page 1: what is this machine? A new taOS controller, or a join to one that
// already exists (the design's step 1, first-run-setup-20261209.md). Wording
// and marks per the polish pass (msg 10125 item 6, item 1).
Item {
    id: page
    signal continueSetup(string role)
    signal machineNameEdited(string value)
    property string role
    property string machineName
    property bool busy
    property string errorText

    // Phone width: compact margins so everything stays above the fold.
    readonly property bool narrowMode: parent ? parent.width < 640 : false

    ColumnLayout {
        anchors { fill: parent; margins: page.narrowMode ? 20 : 28 }
        spacing: page.narrowMode ? 12 : 18

        Txt {
            text: qsTr("What is this machine?")
            font.pixelSize: TaosStyle.titleSize
            font.weight: Font.DemiBold
        }
        Txt {
            Layout.fillWidth: true
            text: qsTr("A controller runs taOS and answers for this machine. A join connects to a controller that already exists.")
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }

        // Two role cards, each with its drawn mark (msg 10125 items 1 and 6).
        RowLayout {
            Layout.fillWidth: true
            spacing: 14

            RoleCard {
                Layout.fillWidth: true
                Layout.preferredHeight: page.narrowMode ? 140 : 150
                mark: "new"
                title: qsTr("Start a new taOS")
                subtitle: qsTr("This machine becomes the controller.")
                chosen: page.role === "controller"
                onActivated: page.continueSetup("controller")
            }
            RoleCard {
                Layout.fillWidth: true
                Layout.preferredHeight: page.narrowMode ? 140 : 150
                mark: "join"
                title: qsTr("Join an existing taOS")
                subtitle: qsTr("Connect to a taOS controller that already exists.")
                chosen: page.role === "join"
                onActivated: page.continueSetup("join")
            }
        }

        // Machine name, with a hint (msg 10125 item 6).
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            Txt { text: qsTr("Machine name"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            C.TextField {
                id: nameField
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                placeholderText: qsTr("For example: living-room, studio, office")
                text: page.machineName
                onTextChanged: page.machineNameEdited(text)
                color: TaosStyle.text
                placeholderTextColor: TaosStyle.textTertiary
                selectionColor: TaosStyle.selection
                selectedTextColor: TaosStyle.text
                font.family: "Inter"
                font.pixelSize: TaosStyle.bodySize
                background: Rectangle {
                    radius: 8
                    color: TaosStyle.track
                    border.width: nameField.activeFocus ? 2 : 1
                    border.color: nameField.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                }
                Accessible.name: qsTr("Machine name")
                Accessible.role: Accessible.EditableText
            }
            Txt {
                Layout.fillWidth: true
                text: qsTr("This is how the machine shows up on your network.")
                color: TaosStyle.textTertiary
                font.pixelSize: TaosStyle.smallSize
                wrapMode: Text.Wrap
            }
        }

        Txt {
            Layout.fillWidth: true
            visible: page.errorText.length > 0
            text: page.errorText
            color: TaosStyle.danger
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Item { Layout.fillWidth: true }
            Btn {
                text: qsTr("Continue")
                enabled: !page.busy && page.role.length > 0
                onClicked: page.continueSetup(page.role)
                Accessible.name: qsTr("Continue")
            }
        }
    }
}