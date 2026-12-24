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
    property string projectShown: ""
    /// A phone shows the note or the form as its own page.
    readonly property bool phoneDetail: root.narrow && (root.composing || engine.currentNoteId !== "")
    readonly property bool saving: engine.busy && !engine.deleting

    NotesEngine {
        id: engine
        objectName: "notesEngine"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
    }

    // another project: a draft or an open form belongs to the old one
    onProjectShownChanged: {
        root.composing = false
        root.editingId = ""
        root.confirmDelete = false
        root.draftTitle = ""
        root.draftBody = ""
    }
    Component.onCompleted: root.projectShown = engine.projectId
    Connections {
        target: engine
        function onProjectIdChanged() { root.projectShown = engine.projectId }
        function onNoteSaved(noteId) {
            root.composing = false
            root.editingId = ""
            root.draftTitle = ""
            root.draftBody = ""
        }
        function onNoteDeleted(noteId) { root.confirmDelete = false }
    }

    function openNew() {
        if (engine.busy)
            return
        root.editingId = ""
        root.draftTitle = ""
        root.draftBody = ""
        root.confirmDelete = false
        engine.clearActionError()
        engine.clearSelection()
        root.composing = true
        titleField.forceActiveFocus()
    }
    function openEdit() {
        if (engine.busy || engine.currentNoteId === "")
            return
        root.editingId = engine.currentNoteId
        root.draftTitle = engine.currentNote.title || ""
        root.draftBody = engine.currentNote.body || ""
        root.confirmDelete = false
        engine.clearActionError()
        root.composing = true
    }
    function openNote(noteId) {
        if (root.composing && engine.busy)
            return
        root.composing = false
        root.editingId = ""
        root.confirmDelete = false
        engine.clearActionError()
        engine.select(noteId)
    }
    function cancelForm() {
        if (engine.busy)
            return
        root.composing = false
        root.editingId = ""
        root.draftTitle = ""
        root.draftBody = ""
        engine.clearActionError()
    }
    function saveForm() {
        if (engine.busy)
            return
        if (root.editingId !== "")
            engine.updateNote(root.editingId, root.draftTitle, root.draftBody)
        else
            engine.createNote(root.draftTitle, root.draftBody)
    }
    function goBack() {
        if (engine.busy)
            return
        if (root.composing) {
            root.cancelForm()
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

                // the form: it stays open while the note is saved, and keeps every letter when saving fails
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.narrow ? 0 : Look.space5
                    spacing: Look.space3
                    visible: root.composing

                    TaosText {
                        text: root.editingId !== "" ? qsTr("Edit note") : qsTr("New note")
                        font.pixelSize: Look.heading
                        font.weight: Font.DemiBold
                        color: Look.text
                    }
                    TaosField {
                        id: titleField
                        objectName: "noteTitleField"
                        Layout.fillWidth: true
                        Layout.minimumHeight: root.narrow ? Look.minHit : 0
                        placeholderText: qsTr("Title")
                        accessibleName: qsTr("Note title")
                        readOnly: root.saving
                        text: root.draftTitle
                        onTextChanged: root.draftTitle = text
                    }
                    C.ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        C.TextArea {
                            objectName: "noteBodyField"
                            placeholderText: qsTr("Write the note in plain text. Markdown is supported when reading.")
                            text: root.draftBody
                            onTextChanged: root.draftBody = text
                            readOnly: root.saving
                            wrapMode: TextEdit.Wrap
                            color: Look.text
                            placeholderTextColor: Look.textTertiary
                            background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: parent.activeFocus ? 2 : 1; border.color: parent.activeFocus ? Look.focusRing : Look.hairline }
                            Accessible.role: Accessible.EditableText
                            Accessible.name: qsTr("Note body")
                        }
                    }
                    TaosText {
                        objectName: "noteFormError"
                        visible: engine.actionError !== "" && !engine.deleting
                        text: engine.actionError
                        color: Look.danger
                        font.pixelSize: Look.small
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                        Accessible.role: Accessible.AlertMessage
                    }
                    RowLayout {
                        Layout.alignment: Qt.AlignRight
                        spacing: Look.space2
                        TaosButton {
                            objectName: "cancelNoteButton"
                            text: qsTr("Cancel")
                            enabled: !engine.busy
                            Layout.minimumHeight: root.narrow ? Look.minHit : 0
                            onClicked: root.cancelForm()
                        }
                        TaosButton {
                            objectName: "saveNoteButton"
                            variant: "primary"
                            text: root.saving ? qsTr("Saving...") : qsTr("Save note")
                            enabled: !engine.busy
                            Layout.minimumHeight: root.narrow ? Look.minHit : 0
                            onClicked: root.saveForm()
                        }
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
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
