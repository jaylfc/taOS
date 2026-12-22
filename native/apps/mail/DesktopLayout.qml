// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

Item {
    id: root
    property var engine

    function focusSearch() { messageList.focusSearch() }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.preferredWidth: 260
            Layout.fillHeight: true
            color: Look.surface
            border.width: 0

            Sidebar {
                anchors.fill: parent
                engine: root.engine
            }

            Rectangle {
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: 1
                color: Look.hairline
            }
        }

        Rectangle {
            Layout.preferredWidth: 360
            Layout.fillHeight: true
            color: Look.ground

        MessageList {
            id: messageList
            anchors.fill: parent
            engine: root.engine
            onMessagePicked: engine.selectMessage(uid)
        }

        Connections {
            target: root.engine
            onSelectedMessageChanged: {
                if (root.engine.selectedUid.isEmpty()) {
                    messageList.list.currentIndex = -1
                } else {
                    messageList.list.currentIndex = root.engine.messages().indexOfUid(root.engine.selectedUid)
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Look.ground

            ReaderPane {
                anchors.fill: parent
                engine: root.engine
            }
        }
    }

    ComposeSheet {
        anchors.fill: parent
        engine: root.engine
        compact: false
    }
}
