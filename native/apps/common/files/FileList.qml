// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The folder's rows under their column headings, and every state the folder can be in.
FocusScope {
    id: root
    required property var engine
    property bool narrow: false
    property int edge: Look.space5
    readonly property int sizeColumn: 96
    readonly property int dateColumn: 140
    readonly property string placeNoun: engine.placeName.replace("this ", "")   // "project", "folder"
    signal opened(var entry)

    function openSelected() { if (engine.selectedRow >= 0) opened(engine.selected) }
    function move(by) { engine.moveSelection(by) }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        visible: root.engine.state === "ready" && root.engine.count > 0

        // the headings sort; on a phone they are the sort choice
        RowLayout {
            readonly property int bar: root.narrow ? Look.minHit : 30
            Layout.fillWidth: true
            Layout.fillHeight: false   // the rows get the height, not the headings
            Layout.preferredHeight: bar
            Layout.maximumHeight: bar
            Layout.leftMargin: root.edge; Layout.rightMargin: root.edge
            spacing: Look.space3
            Heading { objectName: "sort-name"; key: "name"; text: qsTr("Name"); Layout.fillWidth: true; Layout.fillHeight: true }
            Heading { objectName: "sort-size"; key: "size"; text: qsTr("Size"); toEnd: true
                      Layout.preferredWidth: root.narrow ? 72 : root.sizeColumn }
            Heading { objectName: "sort-date"; key: "date"; text: qsTr("Changed"); toEnd: true
                      Layout.preferredWidth: root.narrow ? 96 : root.dateColumn }
        }
        Rectangle { Layout.fillWidth: true; Layout.leftMargin: root.edge; Layout.rightMargin: root.edge
                    implicitHeight: 1; color: Look.hairline }

        ListView {
            id: list
            objectName: "filesList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            focus: true
            clip: true
            activeFocusOnTab: true
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: false
            model: root.engine.rows
            currentIndex: -1
            topMargin: Look.space1
            bottomMargin: Look.space1
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Files in %1").arg(root.engine.path === "" ? qsTr("the %1").arg(root.placeNoun) : root.engine.path)
            C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }
            delegate: FileRow {
                width: list.width
                edge: root.edge
                narrow: root.narrow
                sizeColumn: root.sizeColumn
                dateColumn: root.dateColumn
                selected: root.engine.selectedName === name
                focusShown: list.activeFocus && selected
                onClicked: {
                    root.engine.select(name)
                    list.forceActiveFocus()
                    root.openSelected()
                }
            }
            function follow() { if (root.engine.selectedRow >= 0) positionViewAtIndex(root.engine.selectedRow, ListView.Contain) }
            Keys.onUpPressed: { root.move(-1); follow() }
            Keys.onDownPressed: { root.move(1); follow() }
            Keys.onReturnPressed: root.openSelected()
            Keys.onEnterPressed: root.openSelected()
            Keys.onPressed: (event) => {
                const page = Math.max(1, Math.floor(height / Look.minHit) - 1)
                if (event.key === Qt.Key_Home) root.move(-root.engine.count)
                else if (event.key === Qt.Key_End) root.move(root.engine.count)
                else if (event.key === Qt.Key_PageUp) root.move(-page)
                else if (event.key === Qt.Key_PageDown) root.move(page)
                else if (event.key === Qt.Key_Backspace || (event.key === Qt.Key_Up && event.modifiers & Qt.AltModifier)) root.engine.up()
                else return
                event.accepted = true
                follow()
            }
        }
    }
    // Backspace also leaves a folder that has nothing to select.
    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Backspace) { root.engine.up(); event.accepted = true }
    }

    // loading: rows shaped like files
    ColumnLayout {
        objectName: "filesLoading"
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.edge }
        visible: root.engine.state === "loading"
        spacing: Look.space4
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Loading files")
        Repeater {
            model: 6
            RowLayout {
                required property int index
                spacing: Look.space3
                Skeleton { implicitWidth: 28; implicitHeight: 28 }
                Skeleton { implicitWidth: 140 + (index % 3) * 60; implicitHeight: 14 }
                Item { Layout.fillWidth: true }
                Skeleton { implicitWidth: 60; implicitHeight: 12 }
            }
        }
    }
    State_ {
        objectName: "filesEmpty"
        visible: root.engine.state === "ready" && root.engine.count === 0
        glyph: "folder"
        title: root.engine.path === "" ? qsTr("No files yet") : qsTr("This folder is empty")
        detail: root.engine.path === "" ? qsTr("Reports and other files the %1's agents write show up here.").arg(root.placeNoun)
                                        : qsTr("Files put here show up by themselves.")
        action: root.engine.path === "" ? qsTr("Check again") : qsTr("Go up")
        onDone: root.engine.path === "" ? root.engine.refresh() : root.engine.up()
    }
    State_ {
        objectName: "filesRefused"
        visible: root.engine.state === "refused"
        glyph: "lock"
        title: qsTr("These files are not open to you")
        detail: root.engine.errorText
        action: qsTr("Try again")
        onDone: root.engine.refresh()
    }
    State_ {
        objectName: "filesError"
        visible: root.engine.state === "error"
        glyph: "wifi-off"
        tone: "warning"
        title: qsTr("Files could not be loaded")
        detail: root.engine.errorText
        action: qsTr("Try again")
        onDone: root.engine.refresh()
    }

    component State_: ColumnLayout {
        id: stateBox
        property alias glyph: empty.glyph
        property alias title: empty.title
        property alias detail: empty.detail
        property alias tone: empty.tone
        property string action: ""
        signal done()
        anchors.centerIn: parent
        width: Math.min(parent.width - Look.space6, 360)
        spacing: Look.space3
        onVisibleChanged: if (visible && button.visible) button.forceActiveFocus()
        EmptyState { id: empty; Layout.fillWidth: true }
        TaosButton { id: button; Layout.alignment: Qt.AlignHCenter; text: stateBox.action; onClicked: stateBox.done() }
    }
    component Heading: C.AbstractButton {
        id: head
        property string key: ""
        property bool toEnd: false
        readonly property bool on: root.engine.sortKey === key
        implicitHeight: root.narrow ? Look.minHit : 30
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        Accessible.role: Accessible.ColumnHeader
        Accessible.name: !on ? qsTr("Sort by %1").arg(text)
                             : root.engine.ascending ? qsTr("Sorted by %1, press to turn round").arg(text)
                                                     : qsTr("Sorted by %1, turned round").arg(text)
        Accessible.onPressAction: clicked()
        Keys.onReturnPressed: clicked()
        onClicked: root.engine.sortBy(key)
        background: Rectangle {
            radius: Look.radiusControl
            color: head.down ? Look.pressed : head.hovered ? Look.hover : "transparent"
            border.width: head.visualFocus ? 2 : 0
            border.color: Look.focusRing
        }
        contentItem: RowLayout {
            spacing: 2
            Item { visible: head.toEnd; Layout.fillWidth: true }
            TaosText {
                text: head.text
                font.pixelSize: Look.small
                font.weight: head.on ? Font.DemiBold : Font.Medium
                color: head.on ? Look.text : Look.textSecondary
            }
            Glyph {
                visible: head.on
                // name runs A to Z first; size and date largest and newest first
                name: (head.key === "name") === root.engine.ascending ? "chevron-up" : "chevron-down"
                size: 12; stroke: 2; color: Look.textSecondary
            }
            Item { visible: !head.toEnd; Layout.fillWidth: true }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
}
