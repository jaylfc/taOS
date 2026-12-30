// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Ctrl+K and New message: any conversation, and every agent there is none with yet, by part of its name.
Item {
    id: root
    required property var engine
    property bool open: false
    signal chosen(string channelId)
    signal agentChosen(string agent)
    visible: open
    anchors.fill: parent
    z: 50
    objectName: "switcher"

    function show() { open = true; field.text = ""; refilter(); field.forceActiveFocus() }
    function hide() { open = false }
    property var results: []
    readonly property int rowHeight: Look.phoneRoom(Window.width) ? Look.minHit : 36
    function refilter() { results = engine.searchPeople(field.text); list.currentIndex = results.length > 0 ? 0 : -1 }

    Rectangle { anchors.fill: parent; color: Look.ground; opacity: 0.6
        MouseArea { anchors.fill: parent; onClicked: root.hide() } }

    Rectangle {
        width: Math.min(460, parent.width - 32); height: Math.min(380, 56 + list.count * root.rowHeight + 12)
        anchors.horizontalCenter: parent.horizontalCenter; y: 60
        radius: 12; color: Look.raised; border.width: 1; border.color: Look.hairline
        Accessible.role: Accessible.Dialog
        Accessible.name: qsTr("New message or go to a conversation")
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 8; spacing: 6
            C.TextField {
                id: field
                TouchTarget {}
                objectName: "switcherField"
                Layout.fillWidth: true; implicitHeight: 40
                placeholderText: qsTr("Agent or conversation")
                placeholderTextColor: Look.textTertiary
                color: Look.text; font.family: Look.family; font.pixelSize: Look.bodyLarge
                leftPadding: 10
                Accessible.name: qsTr("Agent or conversation name")
                background: Rectangle { radius: 8; color: Look.field; border.width: 2; border.color: Look.focusRing }
                onTextChanged: root.refilter()
                Keys.onDownPressed: list.currentIndex = Math.min(list.count - 1, list.currentIndex + 1)
                Keys.onUpPressed: list.currentIndex = Math.max(0, list.currentIndex - 1)
                Keys.onReturnPressed: root.pick()
                Keys.onEnterPressed: root.pick()
                Keys.onEscapePressed: root.hide()
            }
            ListView {
                id: list
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; model: root.results; currentIndex: 0
                Accessible.role: Accessible.List; Accessible.name: qsTr("Matching conversations")
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: list.width; height: root.rowHeight; radius: 7
                    color: ListView.isCurrentItem ? Look.selection : "transparent"
                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.agent !== "" ? qsTr("Start a chat with %1").arg(modelData.name) : modelData.name
                    Row {
                        anchors.verticalCenter: parent.verticalCenter; x: 10; spacing: 8
                        TaosText { text: modelData.name; font.weight: modelData.unread > 0 ? Font.DemiBold : Font.Normal }
                        TaosText { text: modelData.agent !== "" ? qsTr("Start a chat") : modelData.section; color: Look.textTertiary; font.pixelSize: Look.small }
                    }
                    MouseArea { anchors.fill: parent; onClicked: { list.currentIndex = index; root.pick() } }
                }
            }
        }
    }
    function pick() {
        if (list.currentIndex < 0 || list.currentIndex >= results.length) return
        const hit = results[list.currentIndex]
        hide()
        if (hit.agent !== "") agentChosen(hit.agent)
        else chosen(hit.channelId)
    }
}
