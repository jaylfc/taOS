// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Style 1.0

// Page 1: what is this machine? A new taOS controller, or a join to one that
// already exists (the design's step 1, first-run-setup-20261209.md).
Item {
    id: page
    signal continueSetup(string role)
    signal machineNameEdited(string value)
    property string role
    property string machineName
    property bool busy
    property string errorText

    ColumnLayout {
        anchors { fill: parent; margins: 28 }
        spacing: 18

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

        // Two big role cards.
        RowLayout {
            Layout.fillWidth: true
            spacing: 14

            RoleCard {
                Layout.fillWidth: true
                Layout.preferredHeight: 150
                title: qsTr("This is a new machine")
                subtitle: qsTr("Run taOS here and be the controller.")
                chosen: page.role === "controller"
                onActivated: page.continueSetup("controller")
            }
            RoleCard {
                Layout.fillWidth: true
                Layout.preferredHeight: 150
                title: qsTr("Join another machine")
                subtitle: qsTr("Connect to a taOS controller that already exists.")
                chosen: page.role === "join"
                onActivated: page.continueSetup("join")
            }
        }

        // Machine name.
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            Txt { text: qsTr("Machine name"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            C.TextField {
                id: nameField
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                placeholderText: qsTr("Name this machine")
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
            C.Button {
                text: qsTr("Continue")
                highlighted: true
                enabled: !page.busy && page.role.length > 0
                onClicked: page.continueSetup(page.role)
                Accessible.name: qsTr("Continue")
            }
        }
    }
}