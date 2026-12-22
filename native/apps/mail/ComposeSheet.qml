// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

Rectangle {
    id: root
    property var engine
    property bool compact: false
    visible: engine && engine.composeOpen
    color: Look.scrim
    Accessible.ignored: !visible

    function focusFirst() { toField.forceActiveFocus() }

    MouseArea {
        anchors.fill: parent
        enabled: root.visible
        onClicked: if (root.engine) root.engine.closeCompose()
        Accessible.ignored: true
    }

    GlassPanel {
        id: sheet
        width: root.compact ? Math.min(root.width - 24, 560) : Math.min(640, root.width - 64)
        height: root.compact ? Math.min(root.height - 40, 620) : Math.min(560, root.height - 80)
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.compact ? 12 : 24
        radius: Look.radiusCard
        strong: true

        MouseArea { anchors.fill: parent; onClicked: {} }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Look.space5
            spacing: Look.space3

            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space2

                TaosText {
                    Layout.fillWidth: true
                    text: root.engine && root.engine.replying ? qsTr("Reply") : qsTr("New Message")
                    font.pixelSize: Look.heading
                    font.weight: Font.DemiBold
                    color: Look.text
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }

                TaosButton {
                    objectName: "mail.compose.close"
                    glyph: "close"
                    compact: true
                    variant: "ghost"
                    accessibleName: qsTr("Close compose")
                    onClicked: if (root.engine) root.engine.closeCompose()
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                TaosText {
                    text: qsTr("To")
                    font.pixelSize: Look.caption
                    color: Look.textSecondary
                    font.weight: Font.Medium
                }
                TaosField {
                    id: toField
                    objectName: "mail.compose.to"
                    Layout.fillWidth: true
                    placeholderText: qsTr("name@example.com")
                    accessibleName: qsTr("To")
                    text: root.engine ? root.engine.composeTo : ""
                    onTextEdited: if (root.engine) root.engine.composeTo = text
                    inputMethodHints: Qt.ImhEmailCharactersOnly
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                TaosText {
                    text: qsTr("Subject")
                    font.pixelSize: Look.caption
                    color: Look.textSecondary
                    font.weight: Font.Medium
                }
                TaosField {
                    id: subjectField
                    objectName: "mail.compose.subject"
                    Layout.fillWidth: true
                    placeholderText: qsTr("Subject")
                    accessibleName: qsTr("Subject")
                    text: root.engine ? root.engine.composeSubject : ""
                    onTextEdited: if (root.engine) root.engine.composeSubject = text
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 4
                TaosText {
                    text: qsTr("Message")
                    font.pixelSize: Look.caption
                    color: Look.textSecondary
                    font.weight: Font.Medium
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Look.radiusControl
                    color: Look.field
                    border.width: bodyArea.activeFocus ? 2 : 1
                    border.color: bodyArea.activeFocus ? Look.focusRing : Look.hairline

                    C.ScrollView {
                        anchors.fill: parent
                        anchors.margins: 1
                        C.TextArea {
                            id: bodyArea
                            objectName: "mail.compose.body"
                            wrapMode: TextEdit.Wrap
                            font.family: Look.family
                            font.pixelSize: Look.body
                            color: Look.text
                            placeholderTextColor: Look.textTertiary
                            placeholderText: qsTr("Write your message...")
                            selectionColor: Look.selection
                            selectedTextColor: Look.text
                            leftPadding: 10; rightPadding: 10; topPadding: 8; bottomPadding: 8
                            background: null
                            Accessible.name: qsTr("Message body")
                            Accessible.role: Accessible.EditableText
                            text: root.engine ? root.engine.composeBody : ""
                            onTextChanged: if (root.engine && root.engine.composeBody !== text) root.engine.composeBody = text
                        }
                    }
                }
            }

            TaosText {
                visible: root.engine && root.engine.composeError !== ""
                text: root.engine ? root.engine.composeError : ""
                color: Look.danger
                font.pixelSize: Look.small
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space2

                TaosText {
                    text: qsTr("Ctrl+Enter to send")
                    font.pixelSize: Look.caption
                    color: Look.textTertiary
                }
                Item { Layout.fillWidth: true }

                TaosButton {
                    objectName: "mail.compose.cancel"
                    text: qsTr("Cancel")
                    variant: "ghost"
                    accessibleName: qsTr("Cancel compose")
                    onClicked: if (root.engine) root.engine.closeCompose()
                }

                TaosButton {
                    id: sendButton
                    objectName: "mail.compose.send"
                    text: root.engine && root.engine.sending ? qsTr("Sending...") : qsTr("Send")
                    variant: "primary"
                    accessibleName: qsTr("Send")
                    enabled: root.engine && !root.engine.sending
                    onClicked: if (root.engine) root.engine.send()
                }
            }
        }
    }

    onVisibleChanged: if (visible) Qt.callLater(focusFirst)
}
