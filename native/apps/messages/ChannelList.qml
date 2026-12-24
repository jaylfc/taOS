// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The side column: sections (Agents, Groups, People, Remote) with
// unread counts. Headers and rows are one flat model so a section can collapse.
Item {
    id: root
    required property var engine
    property alias list: list
    signal chosen()
    signal switcherRequested()
    objectName: "channelList"

    readonly property bool isCompact: Look.isCompact(width)

    Rectangle { anchors.fill: parent; color: Look.surface }
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Look.hairline }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 12
            Layout.bottomMargin: isCompact ? (Look.phoneRoom(Window.width) ? 14 : 6) : 0
            spacing: 8
            TaosText {
                text: qsTr("Messages")
                font.pixelSize: Look.sideTitle
                font.weight: Font.DemiBold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Item { Layout.fillWidth: true }
            C.AbstractButton {
                id: sideAction
                TouchTarget {}
                objectName: "sideAction"
                implicitWidth: 32; implicitHeight: 32
                focusPolicy: Qt.StrongFocus
                hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("New message")
                onClicked: root.switcherRequested()
                background: Rectangle { radius: 6; color: sideAction.hovered ? Look.hover : "transparent"
                    border.width: sideAction.visualFocus ? 2 : 0; border.color: Look.focusRing }
                contentItem: MIcon { anchors.centerIn: parent; name: "pencil"; size: 15; color: Look.textSecondary }
            }
        }

        // search box: filters rows by name, hides section heads when typing
        C.TextField {
            id: sideSearch
            objectName: "sideSearch"
            TouchTarget {}
            Layout.fillWidth: true
            Layout.margins: 12
            Layout.topMargin: isCompact ? 4 : 0
            placeholderText: qsTr("Search messages...")
            placeholderTextColor: Look.textTertiary
            color: Look.text; font.family: Look.family; font.pixelSize: Look.body
            background: Rectangle { radius: 8; color: Look.field; border.width: 2; border.color: Look.focusRing }
            onTextChanged: root.engine.setFilter(sideSearch.text)
            Keys.onDownPressed: list.currentIndex = Math.min(list.count - 1, list.currentIndex + 1)
            Keys.onUpPressed: list.currentIndex = Math.max(0, list.currentIndex - 1)
            Keys.onReturnPressed: root.chosen()
            Keys.onEnterPressed: root.chosen()
            Keys.onEscapePressed: root.engine.setFilter("")
        }

        // loading skeleton
        Column {
            Layout.fillWidth: true
            Layout.margins: 12
            spacing: 10
            visible: root.engine.channelsLoading && !root.engine.channelsLoaded
            objectName: "channelSkeleton"
            Repeater {
                model: 7
                Rectangle {
                    width: parent.width * (index % 3 === 0 ? 0.8 : 0.95); height: 34; radius: 6
                    color: Look.field
                    SequentialAnimation on opacity {
                        running: !Look.reduceMotion && parent.visible; loops: Animation.Infinite
                        NumberAnimation { to: 0.5; duration: 700 }
                        NumberAnimation { to: 1.0; duration: 700 }
                    }
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: (root.engine.channelsError !== "" && !root.engine.channelsLoaded) || (root.engine.channelsLoaded && list.count === 0)
            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 32
                spacing: 12
                MEmpty {
                    Layout.fillWidth: true
                    visible: root.engine.channelsError !== "" && !root.engine.channelsLoaded
                    glyph: "alert"; tone: "error"
                    title: qsTr("Can't load conversations")
                    detail: root.engine.channelsError
                    objectName: "channelsError"
                }
                TaosButton {
                    Layout.alignment: Qt.AlignHCenter
                    visible: root.engine.channelsError !== "" && !root.engine.channelsLoaded
                    text: qsTr("Try again")
                    objectName: "channelsRetry"
                    onClicked: root.engine.refresh()
                }
                MEmpty {
                    Layout.fillWidth: true
                    visible: root.engine.channelsLoaded && list.count === 0
                    glyph: "inbox"
                    title: qsTr("No conversations yet")
                    detail: qsTr("Start one with the button above.")
                    objectName: "channelsEmpty"
                }
                TaosButton {
                    Layout.alignment: Qt.AlignHCenter
                    visible: root.engine.channelsLoaded && list.count === 0
                    text: qsTr("New message")
                    objectName: "emptyNewMessage"
                    onClicked: root.switcherRequested()
                }
            }
        }

        Timer {
            id: refreshTimer
            interval: 60000
            running: Window.visible
            triggered: root.engine.channels.refreshTimes()
            repeat: true
        }

        ListView {
            id: list
            objectName: "channelListView"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.engine.channelsLoaded || count > 0
            model: root.engine.channels
            clip: true
            currentIndex: -1
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: false
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Conversations")
            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded }
            delegate: Item {
                id: row
                required property var model
                required property int index
                width: list.width
                height: model.isHeader ? (Look.phoneRoom(Window.width) ? Look.minHit : 30) : 46

                // --- Section header using GroupHeader ---
                GroupHeader {
                    visible: row.model.isHeader
                    anchors.fill: parent
                    title: row.model.section
                    count: row.model.count
                    groupColor: getGroupColor(row.model.section)
                    open: Qt.binding(() => !row.model.collapsed)
                    onClicked: {
                        root.engine.toggleSection(row.model.section)
                    }
                    Glyph {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left; anchors.leftMargin: 8
                        name: open ? "chevron-down" : "chevron-right"
                        size: 12; color: Look.textTertiary
                        Behavior on rotation { NumberAnimation { duration: Look.fast; easing.type: Look.ease } }
                    }
                    TaosText {
                        anchors.left: glyph.right; anchors.leftMargin: 8
                        anchors.right: parent.right; anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.title
                        font.pixelSize: Look.caption; font.weight: Font.DemiBold; font.letterSpacing: 0.6
                        color: root.groupColor
                    }
                    TaosText {
                        anchors.right: parent.right; anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: String(root.count)
                        font.pixelSize: Look.small; font.weight: Font.Medium
                        color: Look.textTertiary
                    }
                }

                // --- Channel row using PersonRow ---
                PersonRow {
                    visible: !row.model.isHeader
                    anchors.fill: parent
                    name: row.model.name
                    status: row.model.lastLine
                    time: row.model.whenText
                    newCount: row.model.unread
                    glyph: row.model.type === "topic" || row.model.type === "group" ? "users"
                           : row.model.type === "dm" && root.engine.agentDm(row.model.name) ? "bot" : "user"
                    person: true
                    personKey: row.model.channelId
                    selected: row.model.channelId === root.engine.selectedId
                    labels: row.model.presence !== "" ? [{text: qsTr("Working"), tone: "green"}] : []
                    muted: row.model.muted
                    opacity: row.model.muted ? 0.6 : 1.0
                    Accessible.description: [status, time,
                        newCount > 0 ? qsTr("%1 new").arg(newCount) : "",
                        muted ? qsTr("muted") : ""].filter(function (s) { return s !== "" }).join(", ")
                }
            }
        }
    }
}

// Helper function to determine group color based on section name
function getGroupColor(section) {
    if (section === "Agents") return Look.hue("blue")
    if (section === "Groups") return Look.hue("orange")
    if (section === "People") return Look.hue("teal")
    return Look.textSecondary
}
