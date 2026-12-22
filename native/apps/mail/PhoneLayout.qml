// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

Item {
    id: root
    property var engine
    property string page: "inbox"

    function focusSearch() {
        if (page !== "inbox")
            page = "inbox"
        messageList.focusSearch()
    }

    Connections {
        target: root.engine
        function onMessageOpened(uid) { root.page = "reader" }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        visible: root.page === "inbox"

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: Look.space4
            spacing: Look.space2

            TaosButton {
                objectName: "mail.phone.mailboxes"
                glyph: "menu"
                compact: true
                variant: "ghost"
                accessibleName: qsTr("Mailboxes")
                onClicked: root.page = "folders"
            }
            TaosText {
                Layout.fillWidth: true
                text: qsTr("Inbox")
                font.pixelSize: Look.heading
                font.weight: Font.DemiBold
                color: Look.text
            }
            TaosButton {
                objectName: "mail.newMessage"
                glyph: "plus"
                compact: true
                variant: "primary"
                accessibleName: qsTr("New Message")
                onClicked: if (root.engine) root.engine.openCompose()
            }
        }

        MessageList {
            id: messageList
            Layout.fillWidth: true
            Layout.fillHeight: true
            engine: root.engine
            compact: true
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        visible: root.page === "reader"

        ReaderPane {
            Layout.fillWidth: true
            Layout.fillHeight: true
            engine: root.engine
            compact: true
            onBackRequested: root.page = "inbox"
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        visible: root.page === "folders"

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: Look.space4
            spacing: Look.space2
            TaosButton {
                objectName: "mail.phone.backInbox"
                glyph: "chevron-left"
                compact: true
                variant: "ghost"
                accessibleName: qsTr("Back to inbox")
                onClicked: root.page = "inbox"
            }
            TaosText {
                Layout.fillWidth: true
                text: qsTr("Mailboxes")
                font.pixelSize: Look.heading
                font.weight: Font.DemiBold
                color: Look.text
            }
        }

        Sidebar {
            Layout.fillWidth: true
            Layout.fillHeight: true
            engine: root.engine
            compact: true
            onFolderPicked: root.page = "inbox"
        }
    }

    ComposeSheet {
        anchors.fill: parent
        engine: root.engine
        compact: true
    }
}
