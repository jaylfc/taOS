// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The side column: title and "+", search and the filter button, the built-in
// agent, the list, and the states the list can be in.
SideList {
    id: side
    property var dir: null
    property string selected: ""
    readonly property bool menuOpen: menu.visible
    signal chosen(string name)

    function focusSearch() { search.forceActiveFocus() }
    function openMenu() { menu.open() }

    title: qsTr("Agents")
    actionGlyph: "plus"
    actionName: qsTr("New agent")
    onAction: dir.openWebWizard()
    // The search row is built here, not by SideList: its filter button cannot show that a filter is on.
    searchable: false

    RowLayout {
        Layout.fillWidth: true
        Layout.bottomMargin: Look.space3
        spacing: Look.space2
        SearchField {
            id: search
            objectName: "searchField"
            Layout.fillWidth: true
            accessibleName: qsTr("Search agents")
            onTextChanged: side.dir.filterText = text
            Keys.onDownPressed: list.enter()
            Keys.onEscapePressed: { text = ""; list.forceActiveFocus() }
        }
        RoundButton {
            id: filterButton
            objectName: "sideFilter"
            size: search.implicitHeight
            glyph: "filter"
            primary: menu.filtersOn
            accessibleName: menu.filtersOn ? qsTr("Filtered: %1. Filter and view").arg(menu.summary) : qsTr("Filter and view")
            onClicked: menu.visible ? menu.close() : menu.open()
        }
        FilterMenu { id: menu; dir: side.dir; anchor: filterButton }
    }

    Chip {
        objectName: "pausedChip"
        Layout.leftMargin: 10
        visible: side.dir.loaded && !side.dir.live
        text: qsTr("paused")
        tone: "warning"
        accessibleName: qsTr("live updates paused")
    }

    AgentRow {
        objectName: "taosAgentRow"
        Layout.fillWidth: true
        visible: side.dir.loaded && side.dir.filterText === "" && !menu.filtersOn
        agentName: "taos-agent"
        name: qsTr("taOS Agent")
        agentState: "running"
        deviceName: qsTr("This device"); deviceKind: "controller"; deviceReach: "online"
        selected: side.selected === "taos-agent"
        onClicked: side.chosen("taos-agent")
    }

    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true

        Column {
            objectName: "skeleton"
            visible: !side.dir.loaded && side.dir.errorText === ""
            width: parent.width
            spacing: Look.space2
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Loading agents")
            Repeater {
                model: 4
                Skeleton { width: parent.width; height: side.touch ? 64 : 54; radius: Look.radiusRow }
            }
        }

        AgentList {
            id: list
            objectName: "agentList"
            anchors.fill: parent
            visible: side.dir.loaded && count > 0
            dir: side.dir
            selected: side.selected
            onChosen: (name) => side.chosen(name)
        }

        EmptyState {
            objectName: "noMatches"
            anchors.centerIn: parent
            width: parent.width - Look.space5
            visible: side.dir.loaded && side.dir.totalCount > 0 && list.count === 0
            glyph: "filter"
            title: qsTr("No agents match")
            detail: qsTr("Change the search or the filters.")
        }
        ColumnLayout {
            objectName: "emptyState"
            anchors.centerIn: parent
            // the shared part's text column is 320 wide and does not shrink: a hair more than the list, centred
            width: Math.min(parent.width + Look.space2, 340)
            visible: side.dir.loaded && side.dir.totalCount === 0 && side.dir.errorText === ""
            spacing: Look.space3
            EmptyState {
                Layout.fillWidth: true
                glyph: "inbox"
                title: qsTr("No agents of your own yet")
                detail: qsTr("An agent is an AI worker that runs in its own container, on this device or another one in your cluster. Deploy one from the web app. Deploying from this window is coming.")
            }
            PillButton {
                objectName: "openWizard"
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Open the web app to deploy")
                accessibleName: qsTr("Open the web app to deploy an agent")
                variant: "primary"
                big: true
                onClicked: side.dir.openWebWizard()
            }
        }
        ColumnLayout {
            objectName: "errorState"
            anchors.centerIn: parent
            width: Math.min(parent.width - Look.space5, 340)
            visible: side.dir.errorText !== "" && !side.dir.loaded
            spacing: Look.space3
            EmptyState {
                Layout.fillWidth: true
                glyph: side.dir.errorKind === "forbidden" ? "shield" : "alert"
                tone: side.dir.errorKind === "forbidden" ? "warning" : "danger"
                title: side.dir.errorKind === "forbidden" ? qsTr("You do not have access to agents")
                     : side.dir.errorKind === "network" ? qsTr("Can't reach the controller") : qsTr("Could not load agents")
                detail: side.dir.errorText
            }
            PillButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); big: true; onClicked: side.dir.refresh() }
        }
    }

    // a failed refresh keeps the last list and says so
    TaosText {
        objectName: "staleBar"
        Layout.fillWidth: true
        visible: side.dir.loaded && side.dir.errorText !== ""
        text: qsTr("Could not refresh: %1").arg(side.dir.errorText)
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        color: Look.warning
        font.pixelSize: Look.small
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
}
