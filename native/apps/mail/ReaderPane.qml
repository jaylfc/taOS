// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

Item {
    id: root
    property var engine
    property bool compact: false
    signal backRequested()

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Look.space5
        spacing: Look.space4

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            visible: root.compact

            TaosButton {
                objectName: "mail.back"
                glyph: "chevron-left"
                text: qsTr("Inbox")
                compact: true
                variant: "ghost"
                accessibleName: qsTr("Back to inbox")
                onClicked: root.backRequested()
            }
            Item { Layout.fillWidth: true }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            TaosText {
                Layout.fillWidth: true
                text: root.engine && root.engine.messageSubject !== "" ? root.engine.messageSubject : qsTr("Select a message")
                font.pixelSize: Look.pageTitle
                font.weight: Font.DemiBold
                color: Look.text
                wrapMode: Text.Wrap
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }

            TaosButton {
                objectName: "mail.reply"
                glyph: "reply"
                text: qsTr("Reply")
                compact: true
                variant: "default"
                accessibleName: qsTr("Reply")
                enabled: root.engine && root.engine.selectedUid !== ""
                onClicked: if (root.engine) root.engine.openReply()
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Look.space1
            visible: root.engine && root.engine.selectedUid !== ""

            TaosText {
                text: root.engine ? root.engine.messageFrom : ""
                font.pixelSize: Look.body
                font.weight: Font.Medium
                color: Look.text
                elide: Text.ElideRight
                Layout.fillWidth: true
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("From %1").arg(text)
            }
            TaosText {
                visible: root.engine && root.engine.messageTo !== ""
                text: root.engine ? qsTr("To %1").arg(root.engine.messageTo) : ""
                font.pixelSize: Look.small
                color: Look.textSecondary
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            TaosText {
                visible: root.engine && root.engine.messageDate !== ""
                text: root.engine ? root.engine.messageDate : ""
                font.pixelSize: Look.small
                color: Look.textTertiary
                font.features: { "tnum": 1 }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: Look.hairline
            visible: root.engine && root.engine.selectedUid !== ""
        }

        Flickable {
            id: bodyFlick
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: bodyText.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: TaosScrollBar { policy: ScrollBar.AsNeeded }

            TaosText {
                id: bodyText
                width: bodyFlick.width
                text: root.engine
                      ? (root.engine.messageLoading ? qsTr("Loading message...")
                         : root.engine.selectedUid === "" ? qsTr("Choose a message to read.")
                         : root.engine.messageBody)
                      : ""
                font.pixelSize: Look.body
                color: root.engine && root.engine.selectedUid === "" ? Look.textSecondary : Look.text
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
    }
}
