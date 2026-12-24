import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The side column: sections (Agents, Groups, People, Remote) with
// unread counts. Headers and rows are one flat model so a section can collapse.
SideList {
    id: root
    title: qsTr("Messages")
    actionGlyph: "pencil"
    actionName: qsTr("New message")
    searchable: true

    implicitWidth: Look.isCompact(Window.width) ? Window.width : Look.sideWidth
    implicitHeight: 600

    ColumnLayout {
        id: slot
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 2

        // loading skeleton
        Column {
            Layout.fillWidth: true
            Layout.margins: 12
            spacing: 10
            visible: engine.channelsLoading && !engine.channelsLoaded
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

        // error / empty states
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: (engine.channelsError !== "" && !engine.channelsLoaded) || (engine.channelsLoaded && list.count === 0)
            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 32
                spacing: 12
                MEmpty {
                    Layout.fillWidth: true
                    visible: engine.channelsError !== "" && !engine.channelsLoaded
                    glyph: "alert"; tone: "error"
                    title: qsTr("Can't load conversations")
                    detail: engine.channelsError
                    objectName: "channelsError"
                }
                TaosButton {
                    Layout.alignment: Qt.AlignHCenter
                    visible: engine.channelsError !== "" && !engine.channelsLoaded
                    text: qsTr("Try again")
                    objectName: "channelsRetry"
                    onClicked: engine.refresh()
                }
                MEmpty {
                    id: emptyState
                    Layout.fillWidth: true
                    visible: engine.channelsLoaded && list.count === 0 && root.query.length === 0
                    glyph: "inbox"
                    title: qsTr("No conversations yet")
                    detail: qsTr("Start one with the button above.")
                    objectName: "channelsEmpty"
                }
                TaosButton {
                    Layout.alignment: Qt.AlignHCenter
                    visible: engine.channelsLoaded && list.count === 0 && root.query.length === 0
                    text: qsTr("New message")
                    objectName: "emptyNewMessage"
                    onClicked: root.switcherRequested()
                }
                MEmpty {
                    id: searchEmptyState
                    Layout.fillWidth: true
                    visible: engine.channelsLoaded && list.count === 0 && root.query.length > 0
                    glyph: "inbox"
                    title: qsTr("Nothing found")
                    detail: qsTr("Start one with the button above.")
                    objectName: "channelsEmptyNothing"
                }
                TaosButton {
                    Layout.alignment: Qt.AlignHCenter
                    visible: engine.channelsLoaded && list.count === 0 && root.query.length > 0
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
            triggered: engine.channels.refreshTimes()
            repeat: true
        }

        ListView {
            id: list
            objectName: "channelListView"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: engine.channelsLoaded || count > 0
            model: engine.channels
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
                    title: row.model.sectionLabel
                    count: row.model.count
                    groupColor: row.model.section === "Agents" ? Look.hue("blue")
                            : row.model.section === "Groups" ? Look.hue("orange")
                            : row.model.section === "People" ? Look.hue("teal")
                            : Look.textSecondary
                    open: Qt.binding(() => !row.model.collapsed)
                    onClicked: {
                        engine.toggleSection(row.model.section)
                        open = Qt.binding(() => !row.model.collapsed)
                    }
                    Glyph {
                        id: glyph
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
                           : row.model.type === "dm" && engine.agentDm(row.model.name) ? "bot" : "user"
                    person: true
                    personKey: row.model.channelId
                    selected: row.model.channelId === engine.selectedId
                    labels: row.model.presence === "working" ? [{text: qsTr("Working"), tone: "green"}] : []
                    muted: row.model.muted
                    opacity: row.model.muted ? 0.6 : 1.0
                    Accessible.description: [status, time,
                        newCount > 0 ? qsTr("%1 new").arg(newCount) : "",
                        muted ? qsTr("muted") : ""].filter(function (s) { return s !== "" }).join(", ")
                }
            }
        }
    }

    property var engine

    Connections {
        target: root.search
        onTextChanged: engine.setFilter(root.search.text)
    }
}
