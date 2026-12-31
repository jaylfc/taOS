// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import QtQuick.Window
import Taos.Apps 1.0
import Taos.Style 1.0

// The left pane: sections (Channels, Agents-DMs, Direct Messages, Remote) with
// unread counts. Headers and rows are one flat model so a section can collapse.
SideList {
    id: root
    required property var engine
    property alias list: list
    signal chosen()
    signal switcherRequested()
    objectName: "channelList"
    title: qsTr("Messages")
    actionGlyph: "pencil"
    actionName: qsTr("New message")
    onAction: root.switcherRequested()
    onQueryChanged: root.engine.filter = root.query

    // why the agent or conversation asked for did not open, when there is none on screen to say it in
    TaosText {
        Layout.fillWidth: true
        Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.topMargin: 6; Layout.bottomMargin: 6
        visible: root.engine.selectedId === "" && root.engine.messagesError !== ""
        text: root.engine.messagesError
        color: Look.danger; font.pixelSize: Look.small; wrapMode: Text.Wrap
        objectName: "openError"
        Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
    }

    // what the menu of a row could not do
    TaosText {
        Layout.fillWidth: true
        Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.topMargin: 6; Layout.bottomMargin: 6
        visible: rowMenu.error !== ""
        text: rowMenu.error
        color: Look.danger; font.pixelSize: Look.small; wrapMode: Text.Wrap
        objectName: "menuError"
        Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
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
        visible: (root.engine.channelsError !== "" && !root.engine.channelsLoaded)
              || (root.engine.channelsLoaded && list.count === 0)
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
                visible: root.engine.channelsLoaded && list.count === 0 && root.query === ""
                glyph: "inbox"
                title: qsTr("No conversations yet")
                detail: qsTr("Start one with the button above.")
                objectName: "channelsEmpty"
            }
            Item {
                Layout.fillWidth: true
                visible: root.query !== "" && list.count === 0
                TaosText {
                    anchors.centerIn: parent
                    objectName: "searchNothing"
                    text: qsTr("Nothing found")
                    font.pixelSize: Look.body
                    color: Look.textSecondary
                }
            }
        }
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

        // The row of the chat that was just opened comes into sight once; a list somebody moves is left alone.
        property bool wantSelected: false
        function showSelected() {
            wantSelected = root.engine.selectedId !== ""
            Qt.callLater(revealSelected)
        }
        function revealSelected() {
            if (!wantSelected)
                return
            const i = root.engine.channels.indexOfChannel(root.engine.selectedId)
            if (i < 0) // a chat made this moment: its row comes with the next list
                return
            wantSelected = false
            forceLayout()
            positionViewAtIndex(i, ListView.Contain)
        }
        onMovementStarted: wantSelected = false
        onCountChanged: if (wantSelected) Qt.callLater(revealSelected)
        Connections {
            target: root.engine
            function onSelectedChanged() { list.showSelected() }
            function onSelectedBumped() { list.showSelected() }
        }
        delegate: Item {
            id: row
            required property var model
            required property int index
            width: list.width
            height: model.isHeader ? (Look.phoneRoom(Window.width) ? Look.minHit : 28) : person.implicitHeight
            function forceFocusInside() { (head.visible ? head : person).forceActiveFocus(Qt.TabFocusReason) }
            function openMenu(point) { rowMenu.openFor(row.model, person, point) }
            GroupHeader {
                id: head
                visible: row.model.isHeader
                anchors.fill: parent
                objectName: row.model.isHeader ? "section_" + row.model.section : ""
                title: row.model.isHeader ? row.model.sectionLabel : ""
                count: row.model.isHeader ? row.model.count : 0
                groupColor: row.model.section === "Agents-DMs" ? Look.hue("blue")
                          : row.model.section === "Channels" ? Look.hue("orange")
                          : row.model.section === "Direct Messages" ? Look.hue("teal")
                          : Look.textSecondary
                open: !row.model.collapsed
                onClicked: { root.engine.toggleSection(row.model.section); open = Qt.binding(() => !row.model.collapsed) }
                Keys.onUpPressed: if (row.index > 0) list.itemAtIndex(row.index - 1)?.forceFocusInside()
                Keys.onDownPressed: list.itemAtIndex(row.index + 1)?.forceFocusInside()
            }
            PersonRow {
                id: person
                visible: !row.model.isHeader
                anchors.fill: parent
                objectName: row.model.isHeader ? "" : "channel_" + row.model.channelId
                name: row.model.name
                status: row.model.lastLine
                time: row.model.whenText
                personKey: row.model.agent !== "" ? row.model.agent : row.model.channelId
                selected: row.model.channelId === root.engine.selectedId
                newCount: selected ? 0 : row.model.unread
                glyph: row.model.type === "topic" || row.model.type === "group" ? "users"
                       : row.model.agent !== "" ? "bot" : ""
                person: glyph === ""
                labels: row.model.presence === "working" ? [{text: qsTr("Working"), tone: "green"}] : []
                opacity: row.model.muted ? 0.6 : 1
                Accessible.description: [status, time, labelText,
                    newCount > 0 ? qsTr("%1 new").arg(newCount) : "",
                    row.model.presence !== "" ? row.model.presence : "",
                    row.model.muted ? qsTr("muted") : ""].filter(function (s) { return s !== "" }).join(", ")
                onClicked: { const id = row.model.channelId; root.chosen(); root.engine.openChannel(id) }
                Keys.onUpPressed: if (row.index > 0) list.itemAtIndex(row.index - 1)?.forceFocusInside()
                Keys.onDownPressed: list.itemAtIndex(row.index + 1)?.forceFocusInside()
                // no click follows a press and hold, and a list that starts to scroll takes the press away
                onPressAndHold: row.openMenu(Qt.point(pressX, pressY))
                Keys.onMenuPressed: row.openMenu(null)
                Keys.onPressed: (e) => {
                    if (e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier)) { row.openMenu(null); e.accepted = true }
                }
                function forceFocusInside() { person.forceActiveFocus(Qt.TabFocusReason) }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad   // a finger has no buttons: every tap would count
                    onTapped: (point) => row.openMenu(point.position)
                }
            }
        }
    }

    ChatRowMenu {
        id: rowMenu
        engine: root.engine
        parent: root
        onChosen: root.chosen()
    }

    Timer {
        interval: 60000; repeat: true
        running: root.Window.visibility !== Window.Hidden
        onTriggered: root.engine.channels.refreshTimes()
    }
}
