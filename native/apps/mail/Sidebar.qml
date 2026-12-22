// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

Item {
    id: root
    property var engine
    property bool compact: false
    signal folderPicked(string name)

    implicitWidth: 240

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Look.space4
        spacing: Look.space3

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            TaosText {
                text: qsTr("Mail")
                font.pixelSize: Look.pageTitle
                font.weight: Font.DemiBold
                color: Look.text
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "mail.newMessage"
                glyph: "plus"
                text: qsTr("New")
                compact: true
                variant: "primary"
                accessibleName: qsTr("New Message")
                onClicked: if (root.engine) root.engine.openCompose()
            }
        }

        GlassPanel {
            Layout.fillWidth: true
            implicitHeight: accountCol.implicitHeight + Look.space4
            radius: Look.radiusCard

            ColumnLayout {
                id: accountCol
                anchors.fill: parent
                anchors.margins: Look.space3
                spacing: Look.space1

                TaosText {
                    text: qsTr("Account")
                    font.pixelSize: Look.caption
                    font.weight: Font.Medium
                    color: Look.textTertiary
                    Accessible.ignored: true
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    Avatar {
                        size: 28
                        name: root.engine ? root.engine.selectedAccountEmail : ""
                        text: root.engine && root.engine.selectedAccountEmail !== "" ? root.engine.selectedAccountEmail.charAt(0).toUpperCase() : "?"
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: root.engine && root.engine.selectedAccountEmail !== "" ? root.engine.selectedAccountEmail : qsTr("No account connected")
                        font.pixelSize: Look.small
                        color: Look.textSecondary
                        elide: Text.ElideRight
                        Accessible.ignored: false
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }
                }
            }
        }

        TaosText {
            text: qsTr("Mailboxes")
            font.pixelSize: Look.caption
            font.weight: Font.DemiBold
            color: Look.textTertiary
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        ListView {
            id: folderList
            objectName: "mail.folderList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: root.engine ? root.engine.folders : null
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Mailboxes")
            ScrollBar.vertical: TaosScrollBar { policy: ScrollBar.AsNeeded }

            delegate: C.AbstractButton {
                id: folderRow
                required property string name
                required property int unread
                required property int index
                width: ListView.view ? ListView.view.width : 200
                implicitHeight: 36
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                objectName: "mail.folder." + name
                Accessible.role: Accessible.ListItem
                Accessible.name: name + (unread > 0 ? qsTr(", %1 unread").arg(unread) : "")
                Accessible.description: root.engine && root.engine.selectedFolder === name ? qsTr("Selected") : ""

                onClicked: {
                    if (root.engine) root.engine.selectFolder(name)
                    root.folderPicked(name)
                }

                background: Rectangle {
                    radius: Look.radiusControl
                    color: root.engine && root.engine.selectedFolder === folderRow.name
                           ? Look.selection
                           : folderRow.down ? Look.pressed
                           : folderRow.hovered ? Look.hover : "transparent"
                    border.width: folderRow.visualFocus ? 2 : 0
                    border.color: folderRow.visualFocus ? Look.focusRing : "transparent"
                }

                contentItem: RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Look.space3
                    anchors.rightMargin: Look.space3
                    spacing: Look.space2

                    Glyph {
                        name: folderRow.name.toLowerCase().indexOf("sent") >= 0 ? "send"
                            : folderRow.name.toLowerCase().indexOf("draft") >= 0 ? "edit"
                            : folderRow.name.toLowerCase().indexOf("trash") >= 0 || folderRow.name.toLowerCase().indexOf("bin") >= 0 ? "trash"
                            : folderRow.name.toLowerCase().indexOf("archive") >= 0 ? "archive"
                            : folderRow.name.toLowerCase().indexOf("spam") >= 0 || folderRow.name.toLowerCase().indexOf("junk") >= 0 ? "warning"
                            : "inbox"
                        size: 14
                        color: root.engine && root.engine.selectedFolder === folderRow.name ? Look.accent : Look.textSecondary
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: folderRow.name
                        font.pixelSize: Look.body
                        font.weight: root.engine && root.engine.selectedFolder === folderRow.name ? Font.DemiBold : Font.Normal
                        color: Look.text
                        elide: Text.ElideRight
                    }
                    TaosText {
                        visible: folderRow.unread > 0
                        text: folderRow.unread
                        font.pixelSize: Look.caption
                        font.weight: Font.DemiBold
                        color: Look.accent
                        font.features: { "tnum": 1 }
                    }
                }
            }
        }

        TaosText {
            visible: root.engine && root.engine.errorText !== ""
            text: root.engine ? root.engine.errorText : ""
            color: Look.danger
            font.pixelSize: Look.small
            wrapMode: Text.Wrap
            Layout.fillWidth: true
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }
}
