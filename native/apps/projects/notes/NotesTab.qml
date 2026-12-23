// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0
import "."

// The project's notes: list, read (markdown), create, delete. Desktop shows list and note side by side;
// phone shows the list and opens the note as its own page.
Item {
    id: root
    required property var context
    required property var board
    required property bool narrow
    required property bool mid
    required property bool active
    required property var startupArgs
    objectName: "notesTab"

    property string filterText: ""
    property bool composing: false
    property bool confirmDelete: false
    property string draftTitle: ""
    property string draftBody: ""

    NotesEngine {
        id: engine
        objectName: "notesEngine"
        projectId: root.context ? root.context.projectId : ""
    }

    onActiveChanged: if (active && engine.state === "loading") engine.refresh()
    Component.onCompleted: if (active) engine.refresh()

    function showDetailPhone() {
        if (root.narrow && phoneStack.depth < 2)
            phoneStack.push(detailPageComponent)
    }
    function openNew() {
        root.composing = true
        root.confirmDelete = false
        root.draftTitle = ""
        root.draftBody = ""
        engine.clearSelection()
        root.showDetailPhone()
    }
    function openNote(noteId) {
        root.composing = false
        root.confirmDelete = false
        engine.select(noteId)
        root.showDetailPhone()
    }
    function doDelete() {
        const id = engine.currentNoteId
        if (id === "")
            return
        engine.deleteNote(id)
        root.confirmDelete = false
        if (root.narrow && phoneStack.depth > 1)
            phoneStack.pop()
    }

    component FilterField: C.TextField {
        placeholderText: qsTr("Filter notes")
        text: root.filterText
        onTextChanged: root.filterText = text
        color: Look.text
        placeholderTextColor: Look.textTertiary
        background: Rectangle {
            radius: Look.radiusControl
            color: Look.field
            border.width: parent.activeFocus ? 2 : 1
            border.color: parent.activeFocus ? Look.focusRing : Look.hairline
        }
        Accessible.role: Accessible.EditableText
        Accessible.name: qsTr("Filter notes")
    }

    component ComposeForm: ColumnLayout {
        spacing: Look.space3
        TaosText { text: qsTr("New note"); font.pixelSize: Look.title; font.weight: Font.DemiBold; color: Look.text }
        C.TextField {
            objectName: "noteTitleField"
            Layout.fillWidth: true
            placeholderText: qsTr("Title")
            text: root.draftTitle
            onTextChanged: root.draftTitle = text
            color: Look.text
            placeholderTextColor: Look.textTertiary
            background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: parent.activeFocus ? 2 : 1; border.color: parent.activeFocus ? Look.focusRing : Look.hairline }
            Accessible.role: Accessible.EditableText
            Accessible.name: qsTr("Note title")
        }
        C.ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            C.TextArea {
                objectName: "noteBodyField"
                placeholderText: qsTr("Write the note in plain text. Markdown is supported when reading.")
                text: root.draftBody
                onTextChanged: root.draftBody = text
                wrapMode: TextEdit.Wrap
                color: Look.text
                placeholderTextColor: Look.textTertiary
                background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: parent.activeFocus ? 2 : 1; border.color: parent.activeFocus ? Look.focusRing : Look.hairline }
                Accessible.role: Accessible.EditableText
                Accessible.name: qsTr("Note body")
            }
        }
        TaosText { visible: engine.actionError !== ""; text: engine.actionError; color: Look.danger; font.pixelSize: Look.small; wrapMode: Text.Wrap; Layout.fillWidth: true }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: Look.space2
            C.Button {
                objectName: "cancelNoteButton"
                text: qsTr("Cancel")
                onClicked: { root.composing = false; root.draftTitle = ""; root.draftBody = ""; if (root.narrow && phoneStack.depth > 1) phoneStack.pop() }
                Accessible.role: Accessible.Button
                Accessible.name: text
            }
            C.Button {
                objectName: "saveNoteButton"
                text: engine.busy ? qsTr("Saving...") : qsTr("Save note")
                enabled: !engine.busy
                onClicked: {
                    engine.createNote(root.draftTitle, root.draftBody)
                    root.composing = false
                    if (root.narrow && phoneStack.depth > 1)
                        phoneStack.pop()
                }
                Accessible.role: Accessible.Button
                Accessible.name: text
            }
        }
    }

    component NotesPane: Item {
        Column {
            anchors.centerIn: parent
            spacing: Look.space3
            visible: engine.state === "loading"
            Repeater { model: 4; delegate: Skeleton { width: 220; height: 44 } }
        }
        ColumnLayout {
            anchors.centerIn: parent
            spacing: Look.space3
            visible: engine.state === "error"
            TaosText { text: engine.errorText; color: Look.textSecondary; wrapMode: Text.Wrap; Layout.maximumWidth: 260 }
            C.Button { objectName: "notesRetryButton"; text: qsTr("Try again"); onClicked: engine.refresh(); Accessible.role: Accessible.Button; Accessible.name: text }
        }
        EmptyState {
            anchors.centerIn: parent
            visible: engine.state === "ready" && engine.filtered(root.filterText).length === 0
            glyph: "pencil"
            title: root.filterText.length > 0 ? qsTr("No notes match") : qsTr("No notes yet")
            detail: root.filterText.length > 0 ? qsTr("Try a different filter.") : qsTr("Create a note to capture ideas for this project.")
        }
        NoteList {
            objectName: "noteList"
            anchors.fill: parent
            visible: engine.state === "ready" && engine.filtered(root.filterText).length > 0
            model: engine.filtered(root.filterText)
            selectedId: engine.currentNoteId
            onSelected: (noteId) => root.openNote(noteId)
        }
    }

    // desktop layout
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.narrow ? Look.space4 : Look.space6
        spacing: Look.space4
        visible: !root.narrow

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosText { text: qsTr("Notes"); font.pixelSize: Look.titleLarge; font.weight: Font.DemiBold; color: Look.text }
            Item { Layout.fillWidth: true }
            C.Button { id: newNoteDesktop; objectName: "newNoteButton"; text: qsTr("New note"); onClicked: root.openNew(); Accessible.role: Accessible.Button; Accessible.name: text }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Look.radius12
            color: Look.panel
            border.width: 1
            border.color: Look.hairline

            RowLayout {
                anchors.fill: parent
                spacing: 0

                ColumnLayout {
                    Layout.preferredWidth: root.mid ? 280 : 340
                    Layout.fillHeight: true
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 56; color: "transparent"
                        RowLayout {
                            anchors.fill: parent; anchors.margins: Look.space3
                            FilterField { objectName: "notesFilterField"; Layout.fillWidth: true }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }
                    NotesPane { Layout.fillWidth: true; Layout.fillHeight: true }
                }

                Rectangle { Layout.fillHeight: true; width: 1; color: Look.hairline }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ComposeForm {
                        anchors.fill: parent
                        anchors.margins: Look.space5
                        visible: root.composing
                    }

                    EmptyState {
                        anchors.centerIn: parent
                        visible: !root.composing && engine.currentNoteId === ""
                        glyph: "file-text"
                        title: qsTr("Select a note")
                        detail: qsTr("Pick a note from the list to read it, or create a new one.")
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Look.space5
                        spacing: Look.space3
                        visible: !root.composing && engine.currentNoteId !== ""
                        NoteView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            note: engine.currentNote
                            noteHtml: engine.currentNoteHtml
                            confirmDelete: root.confirmDelete
                            onRequestDelete: root.confirmDelete = true
                            onConfirmDeleteNow: root.doDelete()
                            onCancelDelete: root.confirmDelete = false
                        }
                        TaosText { visible: engine.actionError !== ""; text: engine.actionError; color: Look.danger; font.pixelSize: Look.small; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    }
                }
            }
        }
    }

    // phone layout
    Item {
        anchors.fill: parent
        visible: root.narrow
        C.StackView { id: phoneStack; anchors.fill: parent; initialItem: listPageComponent }
    }

    Component {
        id: listPageComponent
        Item {
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Look.space4
                spacing: Look.space3
                RowLayout {
                    Layout.fillWidth: true
                    TaosText { text: qsTr("Notes"); font.pixelSize: Look.titleLarge; font.weight: Font.DemiBold; color: Look.text }
                    Item { Layout.fillWidth: true }
                    C.Button { objectName: "newNoteButton"; text: qsTr("New note"); onClicked: root.openNew(); Accessible.role: Accessible.Button; Accessible.name: text }
                }
                FilterField { objectName: "notesFilterField"; Layout.fillWidth: true }
                NotesPane { Layout.fillWidth: true; Layout.fillHeight: true }
            }
        }
    }

    Component {
        id: detailPageComponent
        Item {
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Look.space4
                spacing: Look.space3
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    C.Button {
                        objectName: "noteBackButton"
                        text: qsTr("Back")
                        onClicked: { root.confirmDelete = false; root.composing = false; phoneStack.pop() }
                        Accessible.role: Accessible.Button
                        Accessible.name: text
                    }
                    Item { Layout.fillWidth: true }
                }

                ComposeForm {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: root.composing
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: Look.space3
                    visible: !root.composing && engine.currentNoteId !== ""
                    NoteView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        note: engine.currentNote
                        noteHtml: engine.currentNoteHtml
                        confirmDelete: root.confirmDelete
                        onRequestDelete: root.confirmDelete = true
                        onConfirmDeleteNow: root.doDelete()
                        onCancelDelete: root.confirmDelete = false
                    }
                    TaosText { visible: engine.actionError !== ""; text: engine.actionError; color: Look.danger; font.pixelSize: Look.small; wrapMode: Text.Wrap; Layout.fillWidth: true }
                }
            }
        }
    }
}
