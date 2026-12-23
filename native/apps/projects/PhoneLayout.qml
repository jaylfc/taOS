// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Windows narrower than 700 px: one column on screen. A segmented control (Ready, In progress, Done, each with its
// count) and swiping switch columns. The project is the title (it opens a sheet), the bottom bar holds Board,
// My work and Search, a card opens as a full-screen sheet, and a long press or the dots open the move menu.
Item {
    id: root
    required property var engine
    required property var registry
    readonly property bool inProject: !engine.myWork && engine.selectedProjectId !== ""
    readonly property bool onBoard: registry.currentId === "board"
    readonly property bool pageShown: body.currentIndex === 2   // a tab page is what is on screen
    property alias pageSlot: pageArea
    objectName: "phoneLayout"
    signal membersRequested()
    property string tab: "board"
    property int seg: 0
    readonly property var segModels: root.engine.hideFinished
        ? [engine.readyModel, engine.progressModel]
        : [engine.readyModel, engine.progressModel, engine.doneModel]
    readonly property var segIds: root.engine.hideFinished
        ? ["ready", "inprogress"]
        : ["ready", "inprogress", "done"]
    readonly property bool hasBoard: engine.state === "ready" || engine.state === "loading"

    function openMenu(id) {
        moveMenu.cardId = id
        moveMenu.options = engine.moveOptionsFor(id)
        moveMenu.heading = engine.cardInfo(id).title || ""
        moveMenu.open()
    }
    function showTab(t) {
        const fromSearch = root.tab === "search"
        root.tab = t
        // coming back from Search returns to the project as it was left; Board again goes to the board
        if (t === "board" && !fromSearch) registry.show("board")
        if (t === "mine") engine.selectProject("__mine__")
        else if (t === "board" && engine.myWork) engine.selectProject("")   // the project left for My work
    }
    property bool flagsDone: false
    function runFlags() {
        if (flagsDone) return
        flagsDone = true
        for (const f of engine.takeStartupFlags()) {
            if (f === "tray") tray.open()
            else if (f === "new") newCard.open()
            else if (f === "filters") filterSheet.open()
            else if (f === "palette") root.showTab("search")
            else if (f.indexOf("menu:") === 0) openMenu(f.substring(5))
        }
    }
    Timer { id: flagsTimer; interval: 700; onTriggered: root.runFlags() }
    Component.onCompleted: if (engine.state === "ready") flagsTimer.start()
    Connections {
        target: root.engine
        function onStateChanged() { if (root.engine.state === "ready") flagsTimer.start() }
    }
    Connections {
        target: root.engine
        function onSelectedProjectIdChanged() {}
        function onCardCreated(id) { root.engine.selectCard(id) }
        function onHideFinishedChanged() {
            const maxSeg = root.engine.hideFinished ? 1 : 2
            if (root.seg > maxSeg) root.seg = maxSeg
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ---- top bar ----------------------------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 52
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            spacing: 4
            C.AbstractButton {
                id: titleBtn
                objectName: "projectTitle"
                Layout.fillWidth: true
                implicitHeight: 44
                hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Project: %1. Choose another").arg(root.engine.selectedProjectName)
                onClicked: projectSheet.open()
                background: Rectangle { radius: 10; color: titleBtn.down ? Look.pressed : "transparent" }
                contentItem: RowLayout {
                    spacing: 8
                    TaosText { text: root.engine.selectedProjectName !== "" ? root.engine.selectedProjectName : qsTr("Projects"); font.pixelSize: Look.heading; font.weight: Font.DemiBold; elide: Text.ElideRight
                               Layout.maximumWidth: root.width - 160 }
                    Rectangle { visible: !root.engine.myWork; implicitWidth: 8; implicitHeight: 8; radius: 4
                                color: root.engine.live ? Look.success : root.engine.reconnecting || root.engine.stale ? Look.warning : Look.textTertiary }
                    Glyph { name: "chevron-down"; size: 16; stroke: 2; color: Look.textSecondary }
                    Item { Layout.fillWidth: true }
                }
            }
            C.AbstractButton {
                id: filterBtn
                objectName: "phoneFilterButton"
                visible: root.onBoard
                implicitWidth: 44; implicitHeight: 44
                hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: root.engine.activeFilterCount > 0 ? qsTr("Filters, %1 active").arg(root.engine.activeFilterCount) : qsTr("Filters")
                onClicked: filterSheet.open()
                background: Rectangle { radius: 10; color: filterBtn.down ? Look.pressed : root.engine.activeFilterCount > 0 ? Look.tint(Look.accent, 0.16) : "transparent" }
                contentItem: Item {
                    Glyph { anchors.centerIn: parent; name: "filter"; size: 20; stroke: 1.9; color: root.engine.activeFilterCount > 0 ? Look.accent : Look.textSecondary }
                    Rectangle {
                        visible: root.engine.activeFilterCount > 0
                        anchors { right: parent.right; top: parent.top; rightMargin: 2; topMargin: 4 }
                        width: 16; height: 16; radius: 8; color: Look.accent
                        TaosText { anchors.centerIn: parent; text: root.engine.activeFilterCount; color: Look.accentText; font.pixelSize: Look.caption; font.weight: Font.Bold }
                    }
                }
            }
            C.AbstractButton {
                id: membersBtn
                objectName: "phoneMembersButton"
                visible: !root.engine.myWork && root.engine.selectedProjectId !== ""
                implicitWidth: 44; implicitHeight: 44
                hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Members and invites")
                Accessible.onPressAction: clicked()
                onClicked: root.membersRequested()
                background: Rectangle { radius: 10; color: membersBtn.down ? Look.pressed : membersBtn.hovered ? Look.hover : "transparent"
                                        border.width: membersBtn.visualFocus ? 2 : 0; border.color: Look.focusRing }
                contentItem: Item { Glyph { anchors.centerIn: parent; name: "users"; size: 20; stroke: 1.9; color: Look.textSecondary } }
            }
            TaosButton {
                id: addBtn
                objectName: "phoneNewCard"
                visible: !root.engine.myWork && root.onBoard
                implicitWidth: 44; implicitHeight: 44
                variant: "primary"
                glyph: "plus"
                accessibleName: qsTr("New card")
                enabled: root.engine.actionsEnabled
                onClicked: newCard.open()
            }
        }

        TabStrip {
            Layout.fillWidth: true
            pills: true
            visible: root.tab === "board" && root.inProject
            registry: root.registry
        }

        StatusBanner {
            Layout.fillWidth: true
            tone: "warning"; glyph: "wifi-off"
            text: root.onBoard && root.engine.stale ? qsTr("Home is out of reach. Showing the board as of %1.").arg(root.engine.staleSince) : ""
            actionText: qsTr("Retry"); onAction: root.engine.refresh()
        }
        StatusBanner {
            Layout.fillWidth: true
            tone: "accent"; glyph: "info"
            text: root.onBoard && root.engine.changedAway > 0 ? qsTr("%n card(s) changed while you were away.", "", root.engine.changedAway) : ""
            actionText: qsTr("Dismiss"); onAction: root.engine.dismissChangedAway()
        }
        StatusBanner {
            Layout.fillWidth: true
            tone: "danger"; glyph: "alert"
            text: root.onBoard ? root.engine.actionError : ""
            actionText: qsTr("Dismiss"); onAction: root.engine.clearActionError()
        }

        // ---- body -----------------------------------------------------------------------------
        StackLayout {
            id: body
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.tab === "search" ? 1 : root.inProject && !root.onBoard ? 2 : 0

            ColumnLayout {
                spacing: 8
                Segmented {
                    id: seg
                    objectName: "seg"
                    visible: root.hasBoard
                    Layout.fillWidth: true
                    Layout.leftMargin: 12; Layout.rightMargin: 12; Layout.topMargin: root.inProject ? Look.space2 : 0
                    implicitHeight: 40
                    accessibleName: qsTr("Column")
                    model: root.engine.hideFinished
                        ? [{id: "0", text: qsTr("Ready") + " " + root.engine.readyCount},
                           {id: "1", text: qsTr("In progress") + " " + root.engine.progressCount}]
                        : [{id: "0", text: qsTr("Ready") + " " + root.engine.readyCount},
                           {id: "1", text: qsTr("In progress") + " " + root.engine.progressCount},
                           {id: "2", text: qsTr("Done") + " " + root.engine.doneCount}]
                    currentId: String(root.seg)
                    onActivated: (id) => root.seg = parseInt(id)
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: root.hasBoard
                    C.SwipeView {
                        id: pager
                        anchors.fill: parent
                        visible: root.engine.viewMode !== "lanes" || root.engine.myWork
                        currentIndex: root.seg
                        onCurrentIndexChanged: root.seg = currentIndex
                        clip: true
                                Repeater {
                                    model: root.engine.hideFinished ? 2 : 3
                                    delegate: ListView {
                                        id: col
                                        required property int index
                                        clip: true
                                        layer.enabled: GraphicsInfo.api === GraphicsInfo.Software
                                        spacing: 10
                                        topMargin: 4; bottomMargin: 12
                                        leftMargin: 12; rightMargin: 12
                                        model: root.segModels[index]
                                        reuseItems: true
                                        boundsBehavior: Flickable.StopAtBounds
                                        delegate: BoardTile {
                                            width: col.width - 24
                                            engine: root.engine
                                            sheetMode: true
                                            onMenuAt: (id, item) => root.openMenu(id)
                                        }
                                        footer: Item {
                                            width: col.width
                                            height: (!root.engine.hideFinished && col.index === 2 && root.engine.doneShown < root.engine.doneCount) ? 52 : 8
                                            TaosButton {
                                                visible: !root.engine.hideFinished && col.index === 2 && root.engine.doneShown < root.engine.doneCount
                                                anchors.centerIn: parent
                                                text: qsTr("Show more")
                                                onClicked: root.engine.loadMoreDone()
                                            }
                                        }
                                        TaosText { anchors.centerIn: parent; visible: col.count === 0
                                                   text: root.engine.activeFilterCount > 0 ? qsTr("No cards match") : qsTr("Nothing here")
                                                   color: Look.textTertiary }
                                    }
                                }
                    }
                    // lanes: collapsible sections inside the current column
                    ListView {
                        id: laneList
                        anchors.fill: parent
                        visible: root.engine.viewMode === "lanes" && !root.engine.myWork
                        clip: true
                        spacing: 6
                        model: root.engine.lanes
                         delegate: Column {
                             id: laneItem
                             required property string title
                             required property var ready
                             required property var progress
                             required property var done
                             property bool open: true
                             readonly property var cur: (root.engine.hideFinished && root.seg >= 2) ? ready
                                 : root.seg === 0 ? ready : root.seg === 1 ? progress : done
                             width: laneList.width
                             visible: cur.count > 0
                             spacing: 8
                            C.AbstractButton {
                                width: parent.width; height: 44
                                onClicked: laneItem.open = !laneItem.open
                                Accessible.role: Accessible.Button
                                Accessible.name: (laneItem.open ? qsTr("Fold %1") : qsTr("Open %1")).arg(laneItem.title)
                                contentItem: RowLayout {
                                    Glyph { Layout.leftMargin: 14; name: laneItem.open ? "chevron-down" : "chevron-right"; size: 16; stroke: 2; color: Look.textSecondary }
                                    TaosText { text: laneItem.title; font.weight: Font.DemiBold; font.pixelSize: Look.bodyMedium; Layout.fillWidth: true; elide: Text.ElideRight }
                                    TaosText { text: laneItem.cur.count; color: Look.textSecondary; Layout.rightMargin: 14 }
                                }
                            }
                            Repeater {
                                model: laneItem.open ? laneItem.cur : null
                                delegate: BoardTile {
                                    x: 12
                                    width: laneList.width - 24
                                    engine: root.engine
                                    sheetMode: true
                                    onMenuAt: (id, item) => root.openMenu(id)
                                }
                            }
                        }
                    }
                }
                AttentionStrip {
                    visible: root.hasBoard && !root.engine.myWork
                    Layout.fillWidth: true
                    Layout.leftMargin: 12; Layout.rightMargin: 12; Layout.bottomMargin: 8
                    implicitHeight: 48
                    engine: root.engine
                    onClicked: tray.open()
                }
                StateCard {
                    visible: !root.hasBoard
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    engine: root.engine
                    onRetry: root.engine.refresh()
                    onNewCard: newCard.open()
                }
            }

            // search tab
            ColumnLayout {
                spacing: 8
                TaosField {
                    id: searchField
                    objectName: "phoneSearch"
                    Layout.fillWidth: true
                    Layout.margins: 12
                    implicitHeight: 44
                    placeholderText: qsTr("Search by id or title")
                    accessibleName: qsTr("Search cards")
                    property var hits: root.engine.jumpMatches(text)
                    onTextChanged: hits = root.engine.jumpMatches(text)
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: searchField.hits
                    delegate: C.ItemDelegate {
                        id: hit
                        required property var modelData
                        width: ListView.view.width
                        implicitHeight: 56
                        onClicked: root.engine.selectCard(modelData.id)
                        Accessible.role: Accessible.ListItem
                        Accessible.name: modelData.title
                        contentItem: ColumnLayout {
                            spacing: 2
                            TaosText { text: hit.modelData.title; elide: Text.ElideRight; Layout.fillWidth: true; font.pixelSize: Look.bodyMedium }
                            TaosText { text: hit.modelData.id + " · " + hit.modelData.status; color: Look.textTertiary; font.pixelSize: Look.small }
                        }
                    }
                    EmptyState { anchors.centerIn: parent; visible: searchField.text !== "" && searchField.hits.length === 0; glyph: "search"; title: qsTr("No card matches") }
                }
            }

            Item { id: pageArea }   // another tab's page
        }

        BottomTabBar {
            Layout.fillWidth: true
            objectName: "phoneTabs"
            model: [{id: "board", text: qsTr("Board"), glyph: "columns"}, {id: "mine", text: qsTr("My work"), glyph: "user"},
                    {id: "search", text: qsTr("Search"), glyph: "search"}]
            currentId: root.tab === "board" && root.engine.myWork ? "mine" : root.tab
            onActivated: (id) => root.showTab(id)
        }
    }

    // ---- the card as a full-screen sheet --------------------------------------------------------
    CardInspector {
        id: cardSheet
        objectName: "cardSheet"
        anchors.fill: parent
        phone: true
        engine: root.engine
        visible: root.engine.selectedCardId !== "" && (root.onBoard || root.tab === "search")
        onMoveMenuRequested: (id, item) => root.openMenu(id)
        onOpenCard: (id) => root.engine.selectCard(id)
    }

    // ---- sheets -----------------------------------------------------------------------------------
    MoveMenu {
        id: moveMenu
        property string cardId: ""
        parent: C.Overlay.overlay
        sheet: true
        onChosen: (opt) => root.engine.moveCard(cardId, opt)
    }
    NewCard { id: newCard; parent: C.Overlay.overlay; engine: root.engine; sheet: true }
    TrayPanel { id: tray; parent: C.Overlay.overlay; engine: root.engine; sheet: true; onMenuAt: (id, item) => root.openMenu(id) }
    C.Popup {
        id: projectSheet
        parent: C.Overlay.overlay
        objectName: "projectSheet"
        modal: true; dim: true; focus: true
        width: parent ? parent.width : 390
        x: 0; y: parent ? parent.height - height : 0
        padding: 12
        height: Math.min(parent ? parent.height * 0.7 : 500, listProjects.contentHeight + 70)
        C.Overlay.modal: Rectangle { color: Look.scrim }
        background: Rectangle { radius: 16; color: Look.ground; border.width: 1; border.color: Look.hairline }
        contentItem: ColumnLayout {
            spacing: 6
            TaosText { text: qsTr("Projects"); font.pixelSize: Look.title; font.weight: Font.DemiBold; Layout.margins: 4 }
            ListView {
                id: listProjects
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                model: root.engine.projects
                delegate: C.ItemDelegate {
                    id: pr
                    required property string projectId
                    required property string name
                    required property int ready
                    required property int progress
                    width: ListView.view.width
                    implicitHeight: 52
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: name
                    Accessible.checked: root.engine.selectedProjectId === projectId
                    onClicked: { projectSheet.close(); root.tab = "board"; root.engine.selectProject(projectId) }
                    background: Rectangle { radius: 10; color: root.engine.selectedProjectId === pr.projectId ? Look.selection : pr.down ? Look.pressed : "transparent" }
                    contentItem: RowLayout {
                        spacing: 10
                        Glyph { name: "columns"; size: 18; stroke: 1.8; color: Look.textSecondary }
                        TaosText { text: pr.name; Layout.fillWidth: true; font.pixelSize: Look.bodyMedium; elide: Text.ElideRight }
                        TaosText { visible: pr.ready >= 0; text: pr.ready + (pr.progress > 0 ? " · " + pr.progress : ""); color: Look.textTertiary }
                    }
                }
            }
        }
    }
    C.Popup {
        id: filterSheet
        parent: C.Overlay.overlay
        objectName: "filterSheet"
        modal: true; dim: true; focus: true
        width: parent ? parent.width : 390
        x: 0; y: parent ? parent.height - height : 0
        padding: 16
        C.Overlay.modal: Rectangle { color: Look.scrim }
        background: Rectangle { radius: 16; color: Look.ground; border.width: 1; border.color: Look.hairline }
        contentItem: ColumnLayout {
            spacing: 12
            Segmented {
                Layout.fillWidth: true
                implicitHeight: 40
                accessibleName: qsTr("View")
                model: [{id: "kanban", text: qsTr("Columns"), glyph: "columns"}, {id: "lanes", text: qsTr("Lanes"), glyph: "rows"}]
                currentId: root.engine.viewMode
                onActivated: (id) => root.engine.viewMode = id
            }
            TaosField {
                Layout.fillWidth: true
                implicitHeight: 44
                placeholderText: qsTr("Search cards")
                text: root.engine.filterSearch
                onTextEdited: root.engine.setSearch(text)
            }
            FilterPanel { Layout.fillWidth: true; engine: root.engine }
            TaosButton { objectName: "filterDone"; Layout.fillWidth: true; implicitHeight: 44; text: qsTr("Done"); variant: "primary"; onClicked: filterSheet.close() }
        }
    }
}
