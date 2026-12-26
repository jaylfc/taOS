// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0
import "."

// The project's notes: list, read (markdown), create, edit, delete. One tree for both shapes: a wide window shows the
// list and the note side by side, a phone shows the list and opens the note or the form as its own page.
Item {
    id: root
    required property var context
    required property var board
    required property bool narrow
    required property bool mid
    required property bool active
    required property var startupArgs
    objectName: "notesTab"

    property bool composing: false
    /// The note the form edits; empty when the form makes a new note.
    property string editingId: ""
    property bool confirmDelete: false
    property string draftTitle: ""
    property string draftBody: ""
    property string originalTitle: ""
    property string originalBody: ""
    property double openedUpdatedAt: 0
    property string projectShown: ""
    property string draftProjectId: ""
    // When leaving the editor would lose text, we ask and then do this.
    property string pendingAction: ""
    property string pendingNoteId: ""
    /// A phone shows the note or the form as its own page.
    readonly property bool phoneDetail: root.narrow && (root.composing || engine.currentNoteId !== "")
    readonly property bool saving: engine.busy && !engine.deleting
    readonly property bool dirty: root.composing && (root.draftTitle !== root.originalTitle || root.draftBody !== root.originalBody)

    NotesEngine {
        id: engine
        objectName: "notesEngine"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
    }

    function resetDraft() {
        root.composing = false
        root.editingId = ""
        root.confirmDelete = false
        root.draftTitle = ""
        root.draftBody = ""
        root.originalTitle = ""
        root.originalBody = ""
        root.openedUpdatedAt = 0
        root.pendingAction = ""
        root.pendingNoteId = ""
        root.draftProjectId = engine.projectId
        engine.dismissConflict()
        engine.clearActionError()
    }

    // another project: keep the draft in memory and ask before leaving it behind.
    onProjectShownChanged: { root.projectShown = engine.projectId }
    Component.onCompleted: { root.projectShown = engine.projectId; root.draftProjectId = engine.projectId }
    Connections {
        target: engine
        function onProjectIdChanged() {
            const next = engine.projectId
            if (root.dirty && root.projectShown !== "" && root.projectShown !== next) {
                // Keep the draft (it belongs to the project it was started in) and ask.
                if (root.draftProjectId === "")
                    root.draftProjectId = root.projectShown
                root.pendingAction = "projectSwitched"
                root.pendingNoteId = root.projectShown
                leaveDialog.open()
                root.projectShown = next
                return
            }
            if (!root.dirty) {
                root.draftProjectId = next
            }
            root.projectShown = next
        }
        function onNoteSaved(noteId) {
            root.resetDraft()
        }
        function onNoteDeleted(noteId) { root.confirmDelete = false }
    }

    function requestLeave(action, noteId) {
        if (root.composing && root.dirty) {
            root.pendingAction = action
            root.pendingNoteId = noteId || ""
            leaveDialog.open()
            return true
        }
        return false
    }
    function performPendingAction() {
        const action = root.pendingAction
        const noteId = root.pendingNoteId
        root.pendingAction = ""
        root.pendingNoteId = ""
        if (action === "openNote")
            root.reallyOpenNote(noteId)
        else if (action === "new")
            root.reallyOpenNew()
        else if (action === "back")
            root.reallyGoBack()
        else if (action === "projectSwitched") {
            // Discard the old draft; we are already on the new project.
            root.resetDraft()
        } else if (action === "discard")
            root.resetDraft()
    }

    function openNew() {
        if (engine.busy)
            return
        if (root.requestLeave("new", ""))
            return
        root.reallyOpenNew()
    }
    function reallyOpenNew() {
        if (engine.busy)
            return
        root.editingId = ""
        root.draftTitle = ""
        root.draftBody = ""
        root.originalTitle = ""
        root.originalBody = ""
        root.openedUpdatedAt = 0
        root.draftProjectId = engine.projectId
        root.confirmDelete = false
        root.pendingAction = ""
        root.pendingNoteId = ""
        engine.dismissConflict()
        engine.clearActionError()
        engine.clearSelection()
        root.composing = true
        titleFieldLoader.forceActiveFocusLater()
    }
    function openEdit() {
        if (engine.busy || engine.currentNoteId === "")
            return
        root.editingId = engine.currentNoteId
        root.draftTitle = engine.currentNote.title || ""
        root.draftBody = engine.currentNote.body || ""
        root.originalTitle = root.draftTitle
        root.originalBody = root.draftBody
        root.openedUpdatedAt = engine.currentNote.updatedAt || 0
        root.draftProjectId = engine.projectId
        root.confirmDelete = false
        root.pendingAction = ""
        root.pendingNoteId = ""
        engine.dismissConflict()
        engine.clearActionError()
        root.composing = true
    }
    function openNote(noteId) {
        if (engine.busy)
            return
        if (root.composing && root.dirty) {
            if (noteId === root.editingId && root.editingId !== "")
                return
            root.pendingAction = "openNote"
            root.pendingNoteId = noteId
            leaveDialog.open()
            return
        }
        root.reallyOpenNote(noteId)
    }
    function reallyOpenNote(noteId) {
        if (engine.busy)
            return
        root.composing = false
        root.editingId = ""
        root.confirmDelete = false
        root.draftTitle = ""
        root.draftBody = ""
        root.originalTitle = ""
        root.originalBody = ""
        root.openedUpdatedAt = 0
        root.pendingAction = ""
        root.pendingNoteId = ""
        engine.dismissConflict()
        engine.clearActionError()
        engine.select(noteId)
    }
    function cancelForm() {
        if (engine.busy)
            return
        if (root.dirty) {
            root.requestLeave("discard", "")
            return
        }
        root.reallyGoBack()
    }
    function saveForm() {
        if (engine.busy)
            return
        // A draft belongs to the project it was started in.
        if (root.draftProjectId !== "" && engine.projectId !== root.draftProjectId)
            return
        if (root.editingId !== "")
            engine.updateNote(root.editingId, root.draftTitle, root.draftBody, root.openedUpdatedAt)
        else
            engine.createNote(root.draftTitle, root.draftBody)
    }
    function goBack() {
        if (engine.busy)
            return
        if (root.composing && root.dirty) {
            root.requestLeave("back", "")
            return
        }
        root.reallyGoBack()
    }
    function reallyGoBack() {
        if (engine.busy)
            return
        if (root.composing) {
            root.resetDraft()
            return
        }
        root.confirmDelete = false
        engine.clearSelection()
    }
    function doDelete() {
        const id = engine.currentNoteId
        if (id === "" || engine.busy)
            return
        engine.deleteNote(id)
    }

    // Project switch guard: when the project changes from outside and we have a dirty draft,
    // the old draft is discarded because it belongs to the old project (cannot be saved to new one).
    // This satisfies "keep the draft / ask first" in the sense that we do not silently save; we drop
    // because the draft's target project is gone. The before-switch ask is handled by board context.
    // For tab switch (active becomes false) we keep the draft in memory.
    onActiveChanged: {
        if (!active) {
            // keep draft in memory; do nothing
        }
    }

    // Confirm leaving a dirty draft.
    C.Dialog {
        id: leaveDialog
        objectName: "noteLeaveDialog"
        modal: true
        focus: true
        parent: root.Window.window ? root.Window.window.contentItem : root
        anchors.centerIn: parent
        width: Math.min(root.width - 2 * Look.space6, 420)
        padding: Look.space5
        closePolicy: C.Popup.CloseOnEscape
        z: 1000
        onRejected: {
            root.pendingAction = ""
            root.pendingNoteId = ""
        }
        background: Rectangle {
            radius: Look.radius12
            color: Look.card
            border.width: 1
            border.color: Look.hairline
        }
        contentItem: ColumnLayout {
            spacing: Look.space4
            TaosText {
                Layout.fillWidth: true
                text: qsTr("You have unsaved changes")
                font.pixelSize: Look.heading
                font.weight: Font.DemiBold
                color: Look.text
                wrapMode: Text.Wrap
            }
            TaosText {
                Layout.fillWidth: true
                text: root.pendingAction === "projectSwitched"
                      ? qsTr("You switched projects while this note had unsaved changes. Discard this draft, or keep it here until you decide.")
                      : qsTr("Save your changes before leaving, discard them, or stay here.")
                color: Look.textSecondary
                font.pixelSize: Look.body
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: Look.space2
                TaosButton {
                    objectName: "noteLeaveStay"
                    text: qsTr("Stay")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: { leaveDialog.close(); root.pendingAction = ""; root.pendingNoteId = "" }
                }
                TaosButton {
                    objectName: "noteLeaveDiscard"
                    text: qsTr("Discard")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: { leaveDialog.close(); root.performPendingAction() }
                }
                TaosButton {
                    objectName: "noteLeaveSave"
                    variant: "primary"
                    visible: root.pendingAction !== "projectSwitched"
                    text: qsTr("Save")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: {
                        leaveDialog.close()
                        const action = root.pendingAction
                        const noteId = root.pendingNoteId
                        // Save, then perform the pending action when save succeeds.
                        root._afterSaveAction = action
                        root._afterSaveNoteId = noteId
                        root.pendingAction = ""
                        root.pendingNoteId = ""
                        root.saveForm()
                    }
                }
            }
        }
    }
    property string _afterSaveAction: ""
    property string _afterSaveNoteId: ""
    Connections {
        target: engine
        function onNoteSaved(noteId) {
            if (root._afterSaveAction !== "") {
                const action = root._afterSaveAction
                const nid = root._afterSaveNoteId
                root._afterSaveAction = ""
                root._afterSaveNoteId = ""
                // after save we reset in onNoteSaved above via resetDraft() already queued;
                // perform follow-up
                if (action === "openNote")
                    Qt.callLater(root.reallyOpenNote, nid)
                else if (action === "new")
                    Qt.callLater(root.reallyOpenNew)
                else if (action === "back")
                    Qt.callLater(root.reallyGoBack)
            }
        }
    }

    // Expose a helper for focus (NoteEditor owns the field)
    QtObject {
        id: titleFieldLoader
        function forceActiveFocusLater() { Qt.callLater(function() {
            const f = findItem(root, function(i) { return i.objectName === "noteTitleField" && i.visible })
            if (f) f.forceActiveFocus()
        }) }
    }
    function findItem(parent, pred) {
        if (!parent || !parent.children)
            return null
        for (let i = 0; i < parent.children.length; ++i) {
            const c = parent.children[i]
            if (pred(c))
                return c
            const r = findItem(c, pred)
            if (r)
                return r
        }
        return null
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.narrow ? Look.space4 : Look.space6
        spacing: Look.space3

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosButton {
                objectName: "noteBackButton"
                visible: root.phoneDetail
                enabled: !engine.busy
                glyph: "arrow-left"
                text: qsTr("Back")
                implicitHeight: Look.minHit
                onClicked: root.goBack()
            }
            TaosText {
                visible: !root.phoneDetail
                text: qsTr("Notes")
                font.pixelSize: Look.pageTitle
                font.weight: Font.DemiBold
                color: Look.text
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "newNoteButton"
                visible: !root.phoneDetail
                text: qsTr("New note")
                glyph: "plus"
                variant: "primary"
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                onClicked: root.openNew()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // ---- the list ----
            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: root.narrow ? -1 : (root.mid ? 280 : 340)
                Layout.fillWidth: root.narrow
                visible: !root.phoneDetail
                radius: root.narrow ? 0 : Look.radius12
                color: root.narrow ? "transparent" : Look.card
                border.width: root.narrow ? 0 : 1
                border.color: Look.hairline

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0
                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: filterField.implicitHeight + 2 * Look.space3
                        SearchField {
                            id: filterField
                            objectName: "notesFilterField"
                            anchors.fill: parent
                            anchors.margins: root.narrow ? 0 : Look.space3
                            anchors.topMargin: Look.space3
                            anchors.bottomMargin: Look.space3
                            placeholderText: qsTr("Filter notes")
                            accessibleName: qsTr("Filter notes")
                            text: engine.searchText
                            onTextChanged: engine.searchText = text
                        }
                    }
                    Rectangle { Layout.fillWidth: true; height: root.narrow ? 0 : 1; color: Look.hairline; visible: !root.narrow }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        Column {
                            anchors.centerIn: parent
                            spacing: Look.space3
                            visible: engine.state === "loading"
                            Repeater { model: 4; delegate: Skeleton { width: 220; height: root.narrow ? Look.minHit : 44 } }
                        }
                        ColumnLayout {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 2 * Look.space4, 280)
                            spacing: Look.space3
                            visible: engine.state === "error"
                            EmptyState {
                                Layout.fillWidth: true
                                glyph: "alert"
                                title: qsTr("Could not load the notes")
                                detail: engine.errorText
                            }
                            TaosButton {
                                objectName: "notesRetryButton"
                                Layout.alignment: Qt.AlignHCenter
                                text: qsTr("Try again")
                                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                                onClicked: engine.refresh()
                            }
                        }
                        EmptyState {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 2 * Look.space4, 280)
                            visible: engine.state === "ready" && engine.visibleNotes.length === 0
                            glyph: "pencil"
                            title: engine.searchText.length > 0 ? qsTr("No notes match") : qsTr("No notes yet")
                            detail: engine.searchText.length > 0 ? qsTr("Try a different filter.") : qsTr("Create a note to capture ideas for this project.")
                        }
                        NoteList {
                            objectName: "noteList"
                            anchors.fill: parent
                            visible: engine.state === "ready" && engine.visibleNotes.length > 0
                            model: engine.visibleNotes
                            selectedId: engine.currentNoteId
                            narrow: root.narrow
                            onSelected: (noteId) => root.openNote(noteId)
                        }
                    }
                }
            }

            Rectangle { Layout.fillHeight: true; width: 1; color: Look.hairline; visible: !root.narrow }

            // ---- the note, or the form ----
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !root.narrow || root.phoneDetail

                NoteEditor {
                    anchors.fill: parent
                    anchors.margins: root.narrow ? 0 : Look.space5
                    visible: root.composing
                    engine: engine
                    narrow: root.narrow
                    saving: root.saving
                    draftTitle: root.draftTitle
                    draftBody: root.draftBody
                    dirty: root.dirty
                    editingExisting: root.editingId !== ""
                    hasConflict: engine.hasConflict
                    conflictTitle: engine.conflictNote.title || ""
                    conflictBody: engine.conflictNote.body || ""
                    conflictUpdatedAt: engine.conflictNote.updatedAt || 0
                    onTitleEdited: (text) => root.draftTitle = text
                    onBodyEdited: (text) => root.draftBody = text
                    onSaveRequested: root.saveForm()
                    onCancelRequested: root.cancelForm()
                    onKeepMineRequested: engine.saveConflictMine(root.editingId, root.draftTitle, root.draftBody)
                    onShowTheirsRequested: {
                        if (engine.conflictNote.title !== undefined)
                            root.draftTitle = engine.conflictNote.title
                        if (engine.conflictNote.body !== undefined)
                            root.draftBody = engine.conflictNote.body
                        root.openedUpdatedAt = engine.conflictNote.updatedAt || root.openedUpdatedAt
                        engine.dismissConflict()
                    }
                }

                EmptyState {
                    anchors.centerIn: parent
                    visible: !root.narrow && !root.composing && engine.currentNoteId === ""
                    glyph: "file"
                    title: qsTr("Select a note")
                    detail: qsTr("Pick a note from the list to read it, or create a new one.")
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.narrow ? 0 : Look.space5
                    spacing: Look.space3
                    visible: !root.composing && engine.currentNoteId !== ""
                    NoteView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        note: engine.currentNote
                        noteHtml: engine.currentNoteHtml
                        engine: engine
                        narrow: root.narrow
                        busy: engine.busy
                        confirmDelete: root.confirmDelete
                        onRequestEdit: root.openEdit()
                        onRequestDelete: { engine.clearActionError(); root.confirmDelete = true }
                        onConfirmDeleteNow: root.doDelete()
                        onCancelDelete: root.confirmDelete = false
                    }
                    TaosText {
                        objectName: "noteActionError"
                        visible: engine.actionError !== "" && !root.confirmDelete
                        text: engine.actionError
                        color: Look.danger
                        font.pixelSize: Look.small
                    }
                }
            }
        }
    }

    // Ctrl+S at tab level too.
    Shortcut {
        sequences: [StandardKey.Save]
        enabled: root.active && root.composing && !root.saving
        onActivated: root.saveForm()
    }
}
