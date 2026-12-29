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

    readonly property bool composing: engine.draftOpen
    readonly property bool dirty: engine.draftDirty
    property bool confirmDelete: false
    readonly property string shownNote: engine.currentNoteId
    /// A phone shows the note or the form as its own page.
    readonly property bool phoneDetail: root.narrow && (root.composing || root.shownNote !== "")

    // The question whether to delete belongs to the note it was asked about.
    onShownNoteChanged: root.confirmDelete = false
    // The form is gone: the keyboard goes on in the note it leaves on screen.
    onComposingChanged: { root.confirmDelete = false; if (!root.composing) Qt.callLater(noteView.focusStart) }
    function saveForm() { engine.saveDraft() }

    NotesEngine {
        id: engine
        objectName: "notesEngine"
        projectId: root.context ? root.context.projectId : ""
        personId: root.board.currentUserId
        keeper: root.context
        active: root.active
    }

    NoteLeaveDialog { objectName: "noteLeaveDialog"; engine: engine }
    Shortcut {
        sequences: [StandardKey.Save]
        enabled: root.active && root.composing
        onActivated: engine.saveDraft()
    }
    // Closing the window with unsaved text asks first, and closes once the text is saved or thrown away.
    Connections {
        target: root.Window.window
        function onClosing(close) { if (!engine.mayClose()) close.accepted = false }
    }
    Connections {
        target: engine
        function onCloseAllowed() { root.Window.window.close() }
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
                onClicked: engine.leave()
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
                onClicked: engine.startNew()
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
                            onSelected: (noteId) => { root.confirmDelete = false; engine.openNote(noteId) }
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

                Flickable {     // a page too short for the form scrolls; a conflict shows its two answers
                    id: formPage
                    anchors.fill: parent
                    anchors.margins: root.narrow ? 0 : Look.space5
                    visible: root.composing
                    contentHeight: editor.height
                    interactive: contentHeight > height
                    boundsBehavior: Flickable.StopAtBounds
                    clip: interactive
                    readonly property real end: engine.hasConflict ? Math.max(0, contentHeight - height) : 0
                    onEndChanged: contentY = end
                    NoteEditor {
                        id: editor
                        width: formPage.width
                        height: Math.max(formPage.height, implicitHeight)
                        engine: engine
                        narrow: root.narrow
                        room: formPage.height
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
                        id: noteView
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        note: engine.currentNote
                        noteHtml: engine.currentNoteHtml
                        engine: engine
                        narrow: root.narrow
                        busy: engine.busy
                        confirmDelete: root.confirmDelete
                        onRequestEdit: engine.startEdit()
                        onRequestDelete: { engine.clearActionError(); root.confirmDelete = true }
                        onConfirmDeleteNow: engine.deleteNote(engine.currentNoteId)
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
}
