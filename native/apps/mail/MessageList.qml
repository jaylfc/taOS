// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

Item {
    id: root
    property var engine
    property bool compact: false
    signal messagePicked(string uid)

    function focusSearch() { searchField.forceActiveFocus() }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: headerCol.implicitHeight + Look.space4
            color: "transparent"

            ColumnLayout {
                id: headerCol
                anchors.fill: parent
                anchors.margins: Look.space4
                spacing: Look.space3

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    TaosText {
                        text: root.engine ? root.engine.selectedFolder : qsTr("Inbox")
                        font.pixelSize: Look.heading
                        font.weight: Font.DemiBold
                        color: Look.text
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosText {
                        visible: root.engine && root.engine.unreadCount > 0
                        text: root.engine ? qsTr("%1 unread").arg(root.engine.unreadCount) : ""
                        font.pixelSize: Look.small
                        color: Look.textSecondary
                        font.features: { "tnum": 1 }
                        Accessible.ignored: false
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }
                    Item { Layout.fillWidth: true }
                    TaosButton {
                        objectName: "mail.refresh"
                        glyph: "refresh"
                        compact: true
                        variant: "ghost"
                        accessibleName: qsTr("Refresh mail")
                        onClicked: if (root.engine) root.engine.refresh()
                    }
                }

                TaosField {
                    id: searchField
                    objectName: "mail.search"
                    Layout.fillWidth: true
                    placeholderText: qsTr("Search mail")
                    accessibleName: qsTr("Search mail")
                    text: root.engine ? root.engine.searchText : ""
                    onTextEdited: if (root.engine) root.engine.searchText = text
                }

                Segmented {
                    id: filterSeg
                    objectName: "mail.filter"
                    Layout.fillWidth: false
                    model: [
                        { label: qsTr("All"), value: "all" },
                        { label: qsTr("Unread"), value: "unread" },
                        { label: qsTr("Flagged"), value: "flagged" }
                    ]
                    currentValue: root.engine ? root.engine.filter : "all"
                    onPicked: (v) => { if (root.engine) root.engine.filter = v }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: Look.hairline
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: list
                objectName: "mail.messageList"
                anchors.fill: parent
                clip: true
                model: root.engine ? root.engine.messages : null
                spacing: 0
                boundsBehavior: Flickable.StopAtBounds
                currentIndex: -1
                Accessible.role: Accessible.List
                Accessible.name: qsTr("Messages")
                ScrollBar.vertical: TaosScrollBar { policy: ScrollBar.AsNeeded }

                delegate: C.AbstractButton {
                    id: row
                    required property string uid
                    required property string from
                    required property string subject
                    required property string date
                    required property string snippet
                    required property bool seen
                    required property bool flagged
                    required property string initials
                    required property int monogramColor
                    required property int index

                    width: ListView.view ? ListView.view.width : 320
                    implicitHeight: 78
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    objectName: "mail.msg." + uid
                    Accessible.role: Accessible.ListItem
                    Accessible.name: (seen ? "" : qsTr("Unread, ")) + from + ", " + subject + ", " + date
                    Accessible.description: snippet

                    onClicked: {
                        if (root.engine) root.engine.selectMessage(uid)
                        root.messagePicked(uid)
                    }

                    background: Rectangle {
                        color: root.engine && root.engine.selectedUid === row.uid
                               ? Look.selection
                               : row.down ? Look.pressed
                               : row.hovered ? Look.hover : "transparent"
                        border.width: row.visualFocus ? 2 : 0
                        border.color: row.visualFocus ? Look.focusRing : "transparent"
                        Rectangle {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: 1
                            color: Look.hairline
                        }
                    }

                    contentItem: RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Look.space4
                        anchors.rightMargin: Look.space4
                        anchors.topMargin: Look.space2
                        anchors.bottomMargin: Look.space2
                        spacing: Look.space3

                        Rectangle {
                            Layout.preferredWidth: 8
                            Layout.preferredHeight: 8
                            radius: 4
                            color: row.seen ? "transparent" : Look.accent
                            Layout.alignment: Qt.AlignTop
                            Layout.topMargin: 6
                            Accessible.ignored: true
                        }

                        Avatar {
                            size: 38
                            name: row.from
                            text: row.initials
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: 2

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Look.space2
                                TaosText {
                                    Layout.fillWidth: true
                                    text: row.from
                                    font.pixelSize: Look.body
                                    font.weight: row.seen ? Font.Normal : Font.DemiBold
                                    color: Look.text
                                    elide: Text.ElideRight
                                }
                                TaosText {
                                    text: row.date
                                    font.pixelSize: Look.caption
                                    color: Look.textTertiary
                                    font.features: { "tnum": 1 }
                                }
                            }

                            TaosText {
                                Layout.fillWidth: true
                                text: row.subject
                                font.pixelSize: Look.small
                                font.weight: row.seen ? Font.Normal : Font.Medium
                                color: Look.text
                                elide: Text.ElideRight
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Look.space2
                                TaosText {
                                    Layout.fillWidth: true
                                    text: row.snippet
                                    font.pixelSize: Look.small
                                    color: Look.textSecondary
                                    elide: Text.ElideRight
                                    maximumLineCount: 1
                                }
                                Glyph {
                                    visible: row.flagged
                                    name: "flag"
                                    size: 12
                                    color: Look.warning
                                }
                            }
                        }
                    }
                }
            }

            EmptyState {
                anchors.centerIn: parent
                visible: !root.engine || (root.engine.messages.rowCount() === 0 && !root.engine.messagesLoading)
                icon: "mail"
                title: root.engine && root.engine.selectedAccountId === "" ? qsTr("No account connected") : qsTr("No messages")
                detail: root.engine && root.engine.selectedAccountId === ""
                        ? qsTr("Connect a mail account to see your inbox.")
                        : qsTr("This mailbox is empty or no messages match the current filter.")
                width: Math.min(parent.width - 32, 320)
            }

            TaosText {
                anchors.centerIn: parent
                visible: root.engine && root.engine.messagesLoading && root.engine.messages.rowCount() === 0
                text: qsTr("Loading messages...")
                color: Look.textSecondary
                font.pixelSize: Look.body
            }
        }
    }
}
