// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Style 1.0

// Page 3: the owner's account (the design's step 3). The password is typed twice
// so a typo is caught before it locks the person out of their own machine.
Item {
    id: page
    signal back()
    signal finish()
    signal usernameEdited(string value)
    signal passwordEdited(string value)
    signal confirmEdited(string value)
    property string username
    property string password
    property string confirm
    property bool busy
    property string errorText

    // Phone width: compact margins so everything stays above the fold.
    readonly property bool narrowMode: parent ? parent.width < 640 : false

    ColumnLayout {
        anchors { fill: parent; margins: page.narrowMode ? 20 : 28 }
        spacing: page.narrowMode ? 12 : 18

        Txt {
            text: qsTr("Your account")
            font.pixelSize: TaosStyle.titleSize
            font.weight: Font.DemiBold
        }
        Txt {
            Layout.fillWidth: true
            text: qsTr("This is the account that owns this machine. Keep the password somewhere you can find it.")
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            Txt { text: qsTr("Username"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            C.TextField {
                id: userField
                TouchTarget {}
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                placeholderText: qsTr("Choose a username")
                text: page.username
                onTextChanged: page.usernameEdited(text)
                color: TaosStyle.text
                placeholderTextColor: TaosStyle.textTertiary
                selectionColor: TaosStyle.selection
                selectedTextColor: TaosStyle.text
                font.family: "Inter"
                font.pixelSize: TaosStyle.bodySize
                background: Rectangle {
                    radius: 8
                    color: TaosStyle.track
                    border.width: userField.activeFocus ? 2 : 1
                    border.color: userField.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                }
                Accessible.name: qsTr("Username")
                Accessible.role: Accessible.EditableText
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            Txt { text: qsTr("Password"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            C.TextField {
                id: passField
                TouchTarget {}
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                placeholderText: qsTr("Choose a password (8 characters or more)")
                text: page.password
                echoMode: TextInput.Password
                onTextChanged: page.passwordEdited(text)
                color: TaosStyle.text
                placeholderTextColor: TaosStyle.textTertiary
                selectionColor: TaosStyle.selection
                selectedTextColor: TaosStyle.text
                font.family: "Inter"
                font.pixelSize: TaosStyle.bodySize
                background: Rectangle {
                    radius: 8
                    color: TaosStyle.track
                    border.width: passField.activeFocus ? 2 : 1
                    border.color: passField.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                }
                Accessible.name: qsTr("Password")
                Accessible.role: Accessible.EditableText
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            Txt { text: qsTr("Confirm password"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            C.TextField {
                id: confirmField
                TouchTarget {}
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                placeholderText: qsTr("Type it again")
                text: page.confirm
                echoMode: TextInput.Password
                onTextChanged: page.confirmEdited(text)
                color: TaosStyle.text
                placeholderTextColor: TaosStyle.textTertiary
                selectionColor: TaosStyle.selection
                selectedTextColor: TaosStyle.text
                font.family: "Inter"
                font.pixelSize: TaosStyle.bodySize
                background: Rectangle {
                    radius: 8
                    color: TaosStyle.track
                    border.width: confirmField.activeFocus ? 2 : 1
                    border.color: confirmField.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                }
                Accessible.name: qsTr("Confirm password")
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
            Btn {
                kind: "secondary"
                text: qsTr("Back")
                enabled: !page.busy
                onClicked: page.back()
                Accessible.name: qsTr("Back")
            }
            Item { Layout.fillWidth: true }
            Btn {
                text: qsTr("Finish")
                enabled: !page.busy && page.username.length > 0 && page.password.length > 0
                onClicked: page.finish()
                Accessible.name: qsTr("Finish")
            }
        }
    }
}