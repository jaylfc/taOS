// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0
import "."

Item {
    id: root
    required property var context
    required property var board
    required property bool narrow
    required property bool mid
    required property bool active
    required property var startupArgs
    objectName: "listsTab"

    property bool phoneOpen: false
    property bool creating: false
    property string confirmListId: ""
    property string confirmEntryId: ""
    readonly property bool phoneDetail: root.narrow && root.phoneOpen && engine.selectedListId !== ""
    readonly property bool showRail: !root.narrow || !root.phoneDetail
    readonly property bool showEntries: !root.narrow || root.phoneDetail
    readonly property bool overlayOpen: entryList.editorOpen || entryList.menuOpen || rail.renameOpen

    ListsEngine {
        id: engine
        objectName: "listsEngine"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
    }
    Connections {
        target: engine
        function onProjectIdChanged() {
            root.phoneOpen = false
            root.creating = false
            root.confirmListId = ""
            root.confirmEntryId = ""
        }
        function onListCreated(listId) {
            root.creating = false
            if (root.narrow)
                root.phoneOpen = true
        }
        function onEntryRefused(text, listId) {
            if (listId === engine.selectedListId && quickAdd.text === "")
                quickAdd.text = text
        }
        function onSelectionChanged() {
            if (engine.selectedListId === "")
                root.phoneOpen = false
        }
        function onMoveAnnouncementChanged() {
            if (root.active && engine.moveAnnouncement !== "")
                root.Accessible.announce(engine.moveAnnouncement)
        }
    }
    function listById(id) {
        for (let i = 0; i < engine.lists.length; ++i)
            if (engine.lists[i].id === id)
                return engine.lists[i]
        return null
    }
    function entryById(id) {
        for (let i = 0; i < engine.entries.length; ++i)
            if (engine.entries[i].id === id)
                return engine.entries[i]
        return null
    }
    function openList(id) {
        engine.selectList(id)
        root.confirmListId = ""
        root.confirmEntryId = ""
        if (root.narrow)
            root.phoneOpen = true
    }
    function goBack() {
        root.phoneOpen = false
        root.confirmListId = ""
        root.confirmEntryId = ""
    }
    function startNewList() {
        engine.clearActionError()
        root.creating = true
        newListField.text = ""
        newListField.forceActiveFocus()
    }
    function submitNewList() {
        if (newListField.text.trim() === "" || engine.creatingList)
            return
        engine.createList(newListField.text)
    }
    function askDeleteList(id) {
        if (id === "")
            return
        engine.clearActionError()
        if (root.narrow && !root.phoneDetail)
            root.openList(id)
        root.confirmEntryId = ""
        root.confirmListId = id
        deleteListConfirm.focusCancel()
    }
    function askRemoveEntry(id) {
        if (id === "")
            return
        engine.clearActionError()
        root.confirmListId = ""
        root.confirmEntryId = id
        removeEntryConfirm.focusCancel()
    }
    function submitEntry() {
        const t = quickAdd.text.trim()
        if (t === "")
            return
        quickAdd.text = ""
        engine.addEntry(t)
        quickAdd.forceActiveFocus()
    }
    function focusQuickAdd() {
        if (root.narrow && !root.phoneDetail && engine.selectedListId !== "")
            root.phoneOpen = true
        quickAdd.forceActiveFocus()
    }
    Shortcut { sequence: "F5"; enabled: root.active; onActivated: engine.refresh() }
    Shortcut { sequence: "Ctrl+N"; enabled: root.active && engine.selectedListId !== ""; onActivated: root.focusQuickAdd() }
    Shortcut {
        sequence: "Escape"
        enabled: root.active && !root.overlayOpen && entryList.draggingId === "" && (root.confirmListId !== "" || root.confirmEntryId !== "" || root.creating || root.phoneDetail)
        onActivated: {
            if (root.confirmListId !== "") root.confirmListId = ""
            else if (root.confirmEntryId !== "") root.confirmEntryId = ""
            else if (root.creating) root.creating = false
            else root.goBack()
        }
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.narrow ? Look.space5 : Look.space6
        spacing: Look.space3

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosButton {
                objectName: "listsBackButton"
                visible: root.phoneDetail
                glyph: "arrow-left"
                text: qsTr("Back")
                implicitHeight: Look.minHit
                implicitWidth: Math.max(contentItem.implicitWidth + 24, Look.minHit)
                onClicked: root.goBack()
            }
            TaosText {
                Layout.fillWidth: true
                text: root.phoneDetail ? (engine.selectedList.title !== undefined && engine.selectedList.title !== ""
                                          ? engine.selectedList.title : qsTr("Untitled list")) : qsTr("Lists")
                font.pixelSize: Look.pageTitle
                font.weight: Font.DemiBold
                color: Look.text
                elide: Text.ElideRight
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            TaosButton {
                objectName: "renameListButton"
                visible: root.phoneDetail && root.confirmListId === ""
                glyph: "pencil"; text: qsTr("Rename"); Accessible.name: qsTr("Rename this list")
                Layout.minimumWidth: Look.minHit; Layout.minimumHeight: Look.minHit
                onClicked: rail.renameList(engine.selectedList)
            }
            TaosButton {
                objectName: "listsRefreshButton"
                visible: !root.narrow
                variant: "ghost"
                glyph: "refresh"
                accessibleName: qsTr("Refresh lists")
                onClicked: engine.refresh()
            }
            TaosButton {
                objectName: "newListButton"
                visible: root.showRail
                text: qsTr("New list")
                glyph: "plus"
                variant: "primary"
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                onClicked: root.startNewList()
            }
        }
        TaosText {
            objectName: "listsRefreshError"
            Layout.fillWidth: true
            visible: engine.refreshError !== ""
            text: engine.refreshError
            color: Look.warning
            font.pixelSize: Look.small
            wrapMode: Text.Wrap
            Accessible.role: Accessible.AlertMessage
            onTextChanged: function(words) { if (visible && root.active && words !== "") Accessible.announce(words) }
        }
        TaosText {
            objectName: "listsActionError"
            Layout.fillWidth: true
            visible: engine.actionError !== ""
            text: engine.actionError
            color: Look.danger
            font.pixelSize: Look.small
            wrapMode: Text.Wrap
            Accessible.role: Accessible.AlertMessage
            onTextChanged: function(words) { if (visible && root.active && words !== "") Accessible.announce(words) }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: Look.space2
            spacing: root.narrow ? 0 : Look.space4

            Rectangle {
                objectName: "listsRail"
                visible: root.showRail
                Layout.fillHeight: true
                Layout.preferredWidth: root.narrow ? -1 : (root.mid ? 240 : 300)
                Layout.fillWidth: root.narrow
                radius: root.narrow ? 0 : Look.radiusCard
                color: root.narrow ? "transparent" : Look.card
                border.width: root.narrow ? 0 : 1
                border.color: Look.hairline

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.narrow ? 0 : Look.space2
                    spacing: Look.space2

                    ColumnLayout {
                        visible: root.creating
                        Layout.fillWidth: true
                        spacing: Look.space2
                        TaosField {
                            id: newListField
                            objectName: "newListField"
                            Layout.fillWidth: true
                            Layout.minimumHeight: root.narrow ? Look.minHit : 0
                            placeholderText: qsTr("List name")
                            accessibleName: qsTr("New list name")
                            onAccepted: root.submitNewList()
                            Keys.onEscapePressed: root.creating = false
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Look.space2
                            Item { Layout.fillWidth: true }
                            TaosButton {
                                objectName: "cancelNewListButton"
                                text: qsTr("Cancel")
                                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                                onClicked: root.creating = false
                            }
                            TaosButton {
                                objectName: "createListButton"
                                text: engine.creatingList ? qsTr("Creating...") : qsTr("Create")
                                variant: "primary"
                                enabled: newListField.text.trim() !== "" && !engine.creatingList
                                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                                onClicked: root.submitNewList()
                            }
                        }
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Column {
                            anchors.centerIn: parent
                            spacing: Look.space2
                            visible: engine.state === "loading"
                            Repeater { model: 4; delegate: Skeleton { width: Math.min(240, root.width - 2 * Look.space4); height: root.narrow ? Look.minHit : 40 } }
                        }
                        ColumnLayout {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 2 * Look.space4, 280)
                            spacing: Look.space3
                            visible: engine.state === "error"
                            EmptyState {
                                Layout.fillWidth: true
                                glyph: "alert"
                                title: qsTr("Could not load the lists")
                                detail: engine.errorText
                            }
                            TaosButton {
                                objectName: "listsRetryButton"
                                Layout.alignment: Qt.AlignHCenter
                                text: qsTr("Try again")
                                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                                onClicked: engine.refresh()
                            }
                        }
                        ColumnLayout {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 2 * Look.space4, 280)
                            spacing: Look.space3
                            visible: engine.state === "ready" && engine.lists.length === 0
                            EmptyState {
                                Layout.fillWidth: true
                                glyph: "checks"
                                title: qsTr("No lists yet")
                                detail: qsTr("Make a list to share jobs, shopping or ideas with this project.")
                            }
                            TaosButton {
                                objectName: "emptyNewListButton"
                                Layout.alignment: Qt.AlignHCenter
                                text: qsTr("New list")
                                glyph: "plus"
                                visible: !root.creating
                                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                                onClicked: root.startNewList()
                            }
                        }
                        ListRail {
                            id: rail
                            anchors.fill: parent
                            visible: engine.state === "ready" && engine.lists.length > 0
                            model: engine.lists
                            engine: engine
                            selectedId: engine.selectedListId
                            markSelected: !root.narrow
                            narrow: root.narrow
                            onPicked: (listId) => root.openList(listId)
                            onDeleteAsked: (listId) => root.askDeleteList(listId)
                        }
                    }
                }
            }
            Item {
                objectName: "listsEntries"
                visible: root.showEntries
                Layout.fillWidth: true
                Layout.fillHeight: true

                EmptyState {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 2 * Look.space4, 320)
                    visible: engine.selectedListId === ""
                    glyph: "checks"
                    title: engine.state === "ready" && engine.lists.length === 0 ? qsTr("Nothing to show yet") : qsTr("Select a list")
                    detail: qsTr("Pick a list from the left to see its entries.")
                }
                ColumnLayout {
                    anchors.fill: parent
                    spacing: Look.space3
                    visible: engine.selectedListId !== ""

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        visible: !root.narrow
                        TaosText {
                            Layout.fillWidth: true
                            text: engine.selectedList.title !== undefined && engine.selectedList.title !== "" ? engine.selectedList.title : qsTr("Untitled list")
                            font.pixelSize: Look.heading
                            font.weight: Font.DemiBold
                            color: Look.text
                            elide: Text.ElideRight
                            Accessible.role: Accessible.Heading
                        }
                        TaosButton {
                            objectName: "renameListButton"
                            visible: root.confirmListId === ""
                            variant: "ghost"; glyph: "pencil"; text: qsTr("Rename")
                            Accessible.name: qsTr("Rename this list")
                            onClicked: rail.renameList(engine.selectedList)
                        }
                        TaosButton {
                            objectName: "deleteListButton"
                            visible: root.confirmListId === ""
                            variant: "ghost"
                            glyph: "trash"
                            text: qsTr("Delete list")
                            onClicked: root.askDeleteList(engine.selectedListId)
                        }
                    }
                    TaosButton {
                        objectName: "deleteListButton"
                        visible: root.narrow && root.confirmListId === ""
                        Layout.alignment: Qt.AlignRight
                        variant: "ghost"
                        glyph: "trash"
                        text: qsTr("Delete list")
                        Layout.minimumHeight: Look.minHit
                        onClicked: root.askDeleteList(engine.selectedListId)
                    }
                    ConfirmBar {
                        id: deleteListConfirm
                        objectName: "deleteListConfirm"
                        visible: root.confirmListId !== ""
                        Layout.fillWidth: true
                        narrow: root.narrow
                        messageName: "deleteListConfirmText"
                        cancelName: "cancelDeleteListButton"
                        confirmName: "confirmDeleteListButton"
                        readonly property var l: root.listById(root.confirmListId)
                        readonly property string n: l && l.title !== "" ? l.title : qsTr("Untitled list")
                        message: !l ? "" : !l.countsKnown ? qsTr("Delete \"%1\"? Its entries go with it. This cannot be undone.").arg(n)
                                 : l.entryCount === 1 ? qsTr("Delete \"%1\" and its 1 entry? This cannot be undone.").arg(n)
                                 : qsTr("Delete \"%1\" and its %2 entries? This cannot be undone.").arg(n).arg(l.entryCount)
                        onCancelled: root.confirmListId = ""
                        onConfirmed: {
                            const id = root.confirmListId
                            root.confirmListId = ""
                            engine.deleteList(id)
                            if (root.narrow)
                                root.phoneOpen = false
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        TaosField {
                            id: quickAdd
                            objectName: "quickAddField"
                            Layout.fillWidth: true
                            Layout.minimumHeight: root.narrow ? Look.minHit : 0
                            placeholderText: qsTr("Add entry...")
                            accessibleName: qsTr("Add entry to %1").arg(engine.selectedList.title !== undefined ? engine.selectedList.title : "")
                            onAccepted: root.submitEntry()
                        }
                        TaosButton {
                            objectName: "quickAddButton"
                            text: qsTr("Add")
                            enabled: quickAdd.text.trim() !== ""
                            Layout.minimumHeight: root.narrow ? Look.minHit : 0
                            onClicked: { root.submitEntry(); quickAdd.forceActiveFocus() }
                        }
                    }
                    Flow {
                        objectName: "listsFilterRow"
                        Layout.fillWidth: true
                        spacing: Look.space2
                        readonly property var statusChoices: [{ value: "all", text: qsTr("All") }].concat(entryList.statusOptions())
                        TaosText {
                            height: statusFilter.implicitHeight
                            text: qsTr("Show:")
                            font.pixelSize: Look.small
                            color: Look.textSecondary
                            verticalAlignment: Text.AlignVCenter
                        }
                        TaosCombo {
                            id: statusFilter
                            objectName: "statusFilterCombo"
                            width: root.narrow ? Math.min(140, parent.width - 56) : 150
                            implicitHeight: root.narrow ? Look.minHit : 34
                            readonly property var choices: parent.statusChoices
                            model: choices.map(function(o) { return o.text })
                            currentIndex: {
                                for (let i = 0; i < choices.length; ++i)
                                    if (choices[i].value === engine.filterStatus)
                                        return i
                                return 0
                            }
                            onActivated: function(index) {
                                const choice = choices[index]
                                if (choice) {
                                    engine.setFilterStatus(choice.value)
                                    Accessible.announce(qsTr("Showing entries with status %1").arg(choice.text))
                                }
                            }
                        }
                        TaosCheck {
                            id: hideDoneCheck; objectName: "hideDoneCheck"
                            height: root.narrow ? Look.minHit : statusFilter.implicitHeight
                            checked: engine.hideDone; text: qsTr("Hide done"); accessibleName: qsTr("Hide done entries")
                            onToggled: {
                                engine.setHideDone(checked)
                                Accessible.announce(checked ? qsTr("Done entries hidden") : qsTr("Done entries shown"))
                            }
                        }
                        TaosText {
                            objectName: "listsFilterNote"; height: statusFilter.implicitHeight
                            visible: engine.filterNote !== ""; text: engine.filterNote
                            font.pixelSize: Look.small; color: Look.textSecondary; verticalAlignment: Text.AlignVCenter
                        }
                    }
                    ConfirmBar {
                        id: removeEntryConfirm
                        objectName: "removeEntryConfirm"
                        visible: root.confirmEntryId !== ""
                        Layout.fillWidth: true
                        narrow: root.narrow
                        cancelName: "cancelRemoveEntryButton"
                        confirmName: "confirmRemoveEntryButton"
                        confirmText: qsTr("Remove")
                        readonly property var e: root.entryById(root.confirmEntryId)
                        message: e ? qsTr("Remove \"%1\" from this list?").arg(e.text) : ""
                        onCancelled: root.confirmEntryId = ""
                        onConfirmed: {
                            const id = root.confirmEntryId
                            root.confirmEntryId = ""
                            engine.deleteEntry(id)
                        }
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Column {
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.top: parent.top
                            anchors.topMargin: Look.space4
                            spacing: Look.space2
                            visible: engine.entriesState === "loading" && engine.entries.length === 0
                            Repeater { model: 3; delegate: Skeleton { width: Math.min(360, root.width - 2 * Look.space4); height: root.narrow ? Look.minHit : 40 } }
                        }
                        ColumnLayout {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 2 * Look.space4, 320)
                            spacing: Look.space3
                            visible: engine.entriesState === "error"
                            EmptyState {
                                Layout.fillWidth: true
                                glyph: "alert"
                                title: qsTr("Could not load the entries")
                                detail: engine.entriesError
                            }
                            TaosButton {
                                objectName: "entriesRetryButton"
                                Layout.alignment: Qt.AlignHCenter
                                text: qsTr("Try again")
                                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                                onClicked: engine.refresh()
                            }
                        }
                        EmptyState {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 2 * Look.space4, 320)
                            visible: engine.entriesState === "ready" && engine.entries.length === 0
                            glyph: "pencil"
                            title: qsTr("No entries yet")
                            detail: qsTr("Type above and press Enter to add one.")
                        }
                        ColumnLayout {
                            objectName: "listsFilterEmpty"
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 2 * Look.space4, 320)
                            spacing: Look.space3
                            visible: engine.entriesState === "ready" && engine.entries.length > 0 && engine.visibleEntries.length === 0
                            EmptyState {
                                Layout.fillWidth: true
                                glyph: "filter"
                                title: qsTr("No entries match")
                                detail: qsTr("Change or clear the filter to see all entries.")
                            }
                            TaosButton {
                                objectName: "showAllEntriesButton"
                                Layout.alignment: Qt.AlignHCenter
                                text: qsTr("Show all")
                                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                                onClicked: {
                                    engine.setFilterStatus("all")
                                    engine.setHideDone(false)
                                }
                            }
                        }
                        EntriesView {
                            id: entryList
                            anchors.fill: parent
                            visible: engine.visibleEntries.length > 0
                            engine: engine
                            narrow: root.narrow
                            onRemoveAsked: (entryId) => root.askRemoveEntry(entryId)
                        }
                    }
                }
            }
        }
    }
}
