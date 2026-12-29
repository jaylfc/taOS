// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The side column: channels under the agent they reach.
// A list already read stays while the next one is asked for.
SideList {
    id: root
    objectName: "channelList"
    property var engine
    readonly property bool compact: Look.isCompact(Window.width)
    signal addAsked()

    title: qsTr("Channels")
    actionGlyph: engine.loaded ? "plus" : ""
    actionName: qsTr("Add channel")
    searchName: qsTr("Search channels")
    searchObjectName: "channelSearch"
    onQueryChanged: engine.query = query
    onAction: addAsked()
    Component.onCompleted: query = engine.query

    NoteCard {
        objectName: "listStale"
        Layout.fillWidth: true
        visible: root.engine.loaded && root.engine.errorText !== ""
        tone: "warning"
        glyph: "wifi-off"
        title: qsTr("This list may be old")
        detail: root.engine.errorText
        buttonText: qsTr("Try again")
        onPressed: root.engine.refresh()
    }
    NoteCard {
        objectName: "listNotice"
        Layout.fillWidth: true
        visible: root.engine.selected === 0 && root.engine.notice !== ""
        tone: "success"
        glyph: "check-circle"
        title: root.engine.notice
    }

    ColumnLayout {
        objectName: "listSkeleton"
        Layout.fillWidth: true
        visible: !root.engine.loaded && root.engine.errorText === ""
        spacing: Look.space2
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Reading the channels")
        Repeater {
            model: 4
            Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 64; radius: Look.radiusRow }
        }
    }
    EmptyState {
        objectName: "loadError"
        Layout.fillWidth: true
        visible: !root.engine.loaded && root.engine.errorText !== ""
        tone: "danger"
        glyph: "wifi-off"
        title: qsTr("The list could not be read")
        detail: root.engine.errorText
    }
    PillButton {
        objectName: "retry"
        Layout.alignment: Qt.AlignHCenter
        visible: !root.engine.loaded && root.engine.errorText !== ""
        big: true
        glyph: "refresh"
        text: qsTr("Try again")
        onClicked: root.engine.refresh()
    }
    EmptyState {
        objectName: "emptyChannels"
        Layout.fillWidth: true
        Layout.topMargin: Look.space5
        visible: root.engine.loaded && root.engine.groups.length === 0
        glyph: "message"
        title: root.engine.count === 0 ? qsTr("No channel yet") : qsTr("Nothing found")
        detail: root.engine.count === 0 ? qsTr("A channel lets people reach an agent from another app.") : ""
    }
    PillButton {
        objectName: "emptyAdd"
        Layout.alignment: Qt.AlignHCenter
        visible: root.engine.loaded && root.engine.count === 0
        big: true
        variant: "primary"
        glyph: "plus"
        text: qsTr("Add channel")
        onClicked: root.addAsked()
    }

    Flickable {
        id: scroll
        objectName: "channelScroll"
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentHeight: rows.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        ColumnLayout {
            id: rows
            width: scroll.width
            spacing: 2
            Repeater {
                model: root.engine.groups
                ColumnLayout {
                    id: group
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        Layout.leftMargin: 10
                        Layout.topMargin: Look.space2
                        Layout.bottomMargin: Look.space1
                        text: group.modelData.title
                        font.pixelSize: Look.line
                        font.weight: Font.DemiBold
                        color: Look.textSecondary
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    Repeater {
                        model: group.modelData.rows
                        ChannelRow {
                            required property var modelData
                            objectName: "channel_" + modelData.id
                            Layout.fillWidth: true
                            row: modelData
                            compact: root.compact
                            selected: !root.compact && root.engine.selected === modelData.id
                            onClicked: root.engine.select(modelData.id)
                        }
                    }
                }
            }
        }
    }
}
