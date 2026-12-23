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

    NotesEngine {
        id: engine
        objectName: "notesEngine"
        projectId: root.context ? root.context.projectId : ""
    }

    onActiveChanged: if (active && engine.state === "loading") engine.refresh()
    Component.onCompleted: if (active) engine.refresh()

    property string draftTitle: ""
    property string draftBody: ""

    function openNew() {
        root.composing = true
        root.confirmDelete = false
        root.draftTitle = ""
        root.draftBody = ""
        engine.clearSelection()
    }

    function openNote(noteId) {
        root.composing = false
        root.confirmDelete = false
        engine.select(noteId)
        if (root.narrow)
            phoneStack.push(detailPageComponent)
    }

    function doDelete() {
        const id = engine.currentNoteId
        if (id === "")
            return
        engine.deleteNote(id)
        root.confirmDelete = false
        if (root.narrow)
            phoneStack.pop()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.narrow ? Look.space4 : Look.space6
        spacing: Look.space4
        visible: !root.narrow

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosText {
                text: qsTr("Notes")
                font.pixelSize: Look.titleLarge
                font.weight: Font.DemiBold
                color: Look.text
            }
            Item { Layout.fillWidth: true }
            C.Button {
                id: newNoteDesktop
                objectName: "newNoteButton"
                text: qsTr("New note")
                onClicked: root.openNew()
                Accessible.role: Accessible.Button
                Accessible.name: text
            }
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
                anchors.margins: 0
                spacing: 0

                // list pane
                ColumnLayout {
                    Layout.preferredWidth: root.mid ? 280 : 340
                    Layout.fillHeight: true
                    spacing: 0

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 56
                        color: "transparent"
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: Look.space3
                            spacing: Look.space2
                            C.TextField {
                                id: filterField
                                objectName: "notesFilterField"
                                Layout.fillWidth: true
                                placeholderText: qsTr("Filter notes")
                                text: root.filterText
                                onTextChanged: root.filterText = text
                                color: Look.text
                                placeholderTextColor: Look.textTertiary
                                background: Rectangle {
                                    radius: Look.radiusControl
                                    color: Look.field
                                    border.width: filterField.activeFocus ? 2 : 1
                                    border.color: filterField.activeFocus ? Look.focusRing : Look.hairline
                                }
                                Accessible.role: Accessible.EditableText
                                Accessible.name: qsTr("Filter notes")
                            }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        // loading
                        Column {
                            anchors.centerIn: parent
                            spacing: Look.space3
                            visible: engine.state === "loading"
                            Repeater {
                                model: 4
                                delegate: Skeleton { width: 240; height: 44 }
                            }
                        }

                        // error
                        ColumnLayout {
                            anchors.centerIn: parent
                            spacing: Look.space3
                            visible: engine.state === "error"
                            TaosText { text: engine.errorText; color: Look.textSecondary; wrapMode: Text.Wrap; Layout.maximumWidth: 260 }
                            C.Button {
                                objectName: "notesRetryButton"
                                text: qsTr("Try again")
                                onClicked: engine.refresh()
                                Accessible.role: Accessible.Button
                                Accessible.name: text
                            }
                        }

                        // empty
                        EmptyState {
                            anchors.centerIn: parent
                            visible: engine.state === "ready" && engine.filtered(root.filterText).length === 0
                            glyph: "pencil"
                            title: root.filterText.length > 0 ? qsTr("No notes match") : qsTr("No notes yet")
                            detail: root.filterText.length > 0 ? qsTr("Try a different filter.") : qsTr("Create a note to capture ideas for this project.")
                        }

                        ListView {
                            id: noteList
                            objectName: "noteList"
                            anchors.fill: parent
                            clip: true
                            visible: engine.state === "ready" && engine.filtered(root.filterText).length > 0
                            model: engine.filtered(root.filterText)
                            spacing: 0
                            currentIndex: -1
                            boundsBehavior: Flickable.StopAtBounds
                            delegate: C.ItemDelegate {
                                id: row
                                required property var modelData
                                required property int index
                                width: ListView.view.width
                                objectName: "noteRow-" + modelData.id
                                padding: Look.space3
                                hoverEnabled: true
                                highlighted: engine.currentNoteId === modelData.id
                                Accessible.role: Accessible.ListItem
                                Accessible.name: modelData.title !== "" ? modelData.title : qsTr("Untitled note")
                                onClicked: root.openNote(modelData.id)
                                background: Rectangle {
                                    color: row.highlighted ? Look.selection : (row.hovered ? Look.hover : "transparent")
                                    Rectangle {
                                        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                                        height: 1; color: Look.hairline
                                    }
                                }
                                contentItem: ColumnLayout {
                                    spacing: 2
                                    TaosText {
                                        Layout.fillWidth: true
                                        text: modelData.title !== "" ? modelData.title : qsTr("Untitled note")
                                        font.pixelSize: Look.body
                                        font.weight: Font.DemiBold
                                        color: Look.text
                                        elide: Text.ElideRight
                                    }
                                    TaosText {
                                        Layout.fillWidth: true
                                        text: modelData.preview !== "" ? modelData.preview : qsTr("No content")
                                        font.pixelSize: Look.small
                                        color: Look.textSecondary
                                        elide: Text.ElideRight
                                    }
                                    TaosText {
                                        Layout.fillWidth: true
                                        text: (modelData.authorId || qsTr("Unknown author")) + " · " + Qt.formatDateTime(new Date(modelData.updatedAt * 1000), "yyyy-MM-dd hh:mm")
                                        font.pixelSize: Look.small
                                        color: Look.textTertiary
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                        }
                    }
                }

                Rectangle { Layout.fillHeight: true; width: 1; color: Look.hairline }

                // detail pane
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    // composing
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Look.space5
                        spacing: Look.space3
                        visible: root.composing

                        TaosText { text: qsTr("New note"); font.pixelSize: Look.title; font.weight: Font.DemiBold; color: Look.text }
                        C.TextField {
                            id: titleField
                            objectName: "noteTitleField"
                            Layout.fillWidth: true
                            placeholderText: qsTr("Title")
                            text: root.draftTitle
                            onTextChanged: root.draftTitle = text
                            color: Look.text
                            placeholderTextColor: Look.textTertiary
                            background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: titleField.activeFocus ? 2 : 1; border.color: titleField.activeFocus ? Look.focusRing : Look.hairline }
                            Accessible.role: Accessible.EditableText
                            Accessible.name: qsTr("Note title")
                        }
                        C.ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            C.TextArea {
                                id: bodyField
                                objectName: "noteBodyField"
                                placeholderText: qsTr("Write the note in plain text. Markdown is supported when reading.")
                                text: root.draftBody
                                onTextChanged: root.draftBody = text
                                wrapMode: TextEdit.Wrap
                                color: Look.text
                                placeholderTextColor: Look.textTertiary
                                background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: bodyField.activeFocus ? 2 : 1; border.color: bodyField.activeFocus ? Look.focusRing : Look.hairline }
                                Accessible.role: Accessible.EditableText
                                Accessible.name: qsTr("Note body")
                            }
                        }
                        TaosText {
                            visible: engine.actionError !== ""
                            text: engine.actionError
                            color: Look.danger
                            font.pixelSize: Look.small
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        RowLayout {
                            Layout.alignment: Qt.AlignRight
                            spacing: Look.space2
                            C.Button {
                                objectName: "cancelNoteButton"
                                text: qsTr("Cancel")
                                onClicked: { root.composing = false; root.draftTitle = ""; root.draftBody = "" }
                                Accessible.role: Accessible.Button
                                Accessible.name: text
                            }
                            C.Button {
                                id: saveBtn
                                objectName: "saveNoteButton"
                                text: engine.busy ? qsTr("Saving...") : qsTr("Save note")
                                enabled: !engine.busy
                                onClicked: {
                                    engine.createNote(root.draftTitle, root.draftBody)
                                    root.composing = false
                                }
                                Accessible.role: Accessible.Button
                                Accessible.name: text
                            }
                        }
                    }

                    // empty detail
                    EmptyState {
                        anchors.centerIn: parent
                        visible: !root.composing && engine.currentNoteId === ""
                        glyph: "file-text"
                        title: qsTr("Select a note")
                        detail: qsTr("Pick a note from the list to read it, or create a new one.")
                    }

                    // note view
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Look.space5
                        spacing: Look.space3
                        visible: !root.composing && engine.currentNoteId !== ""

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Look.space2
                            TaosText {
                                Layout.fillWidth: true
                                text: engine.currentNote.title !== undefined && engine.currentNote.title !== "" ? engine.currentNote.title : qsTr("Untitled note")
                                font.pixelSize: Look.title
                                font.weight: Font.DemiBold
                                color: Look.text
                                wrapMode: Text.Wrap
                            }
                            C.Button {
                                id: deleteBtn
                                objectName: "deleteNoteButton"
                                visible: !root.confirmDelete
                                text: qsTr("Delete")
                                onClicked: root.confirmDelete = true
                                Accessible.role: Accessible.Button
                                Accessible.name: qsTr("Delete note")
                            }
                        }
                        TaosText {
                            text: (engine.currentNote.authorId || qsTr("Unknown author")) + " · " + Qt.formatDateTime(new Date((engine.currentNote.updatedAt || 0) * 1000), "yyyy-MM-dd hh:mm")
                            font.pixelSize: Look.small
                            color: Look.textTertiary
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            visible: root.confirmDelete
                            radius: Look.radiusControl
                            color: Look.tint(Look.danger, 0.10)
                            border.width: 1
                            border.color: Look.tint(Look.danger, 0.35)
                            implicitHeight: confirmCol.implicitHeight + Look.space4
                            ColumnLayout {
                                id: confirmCol
                                anchors.fill: parent
                                anchors.margins: Look.space3
                                spacing: Look.space2
                                TaosText {
                                    Layout.fillWidth: true
                                    text: qsTr("Delete this note? This cannot be undone.")
                                    color: Look.text
                                    wrapMode: Text.Wrap
                                    font.pixelSize: Look.body
                                }
                                RowLayout {
                                    Layout.alignment: Qt.AlignRight
                                    spacing: Look.space2
                                    C.Button {
                                        objectName: "cancelDeleteNoteButton"
                                        text: qsTr("Keep note")
                                        onClicked: root.confirmDelete = false
                                        Accessible.role: Accessible.Button
                                        Accessible.name: text
                                    }
                                    C.Button {
                                        objectName: "confirmDeleteNoteButton"
                                        text: qsTr("Delete note")
                                        onClicked: root.doDelete()
                                        Accessible.role: Accessible.Button
                                        Accessible.name: text
                                    }
                                }
                            }
                        }

                        TaosText {
                            visible: engine.actionError !== ""
                            text: engine.actionError
                            color: Look.danger
                            font.pixelSize: Look.small
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

                        C.ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            C.TextArea {
                                id: bodyView
                                objectName: "noteBodyView"
                                readOnly: true
                                textFormat: TextEdit.RichText
                                text: engine.currentNoteHtml
                                wrapMode: TextEdit.Wrap
                                color: Look.text
                                selectionColor: Look.selection
                                background: Rectangle { color: "transparent" }
                                Accessible.role: Accessible.StaticText
                                Accessible.name: qsTr("Note content")
                                onLinkActivated: (link) => Qt.openUrlExternally(link)
                            }
                        }
                    }
                }
            }
        }
    }

    // phone layout
    Item {
        anchors.fill: parent
        visible: root.narrow

        C.StackView {
            id: phoneStack
            anchors.fill: parent
            initialItem: listPageComponent
        }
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
                    C.Button {
                        objectName: "newNoteButton"
                        text: qsTr("New note")
                        onClicked: { root.openNew(); phoneStack.push(detailPageComponent) }
                        Accessible.role: Accessible.Button
                        Accessible.name: text
                    }
                }
                C.TextField {
                    objectName: "notesFilterField"
                    Layout.fillWidth: true
                    placeholderText: qsTr("Filter notes")
                    text: root.filterText
                    onTextChanged: root.filterText = text
                    color: Look.text
                    placeholderTextColor: Look.textTertiary
                    background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: 1; border.color: Look.hairline }
                    Accessible.role: Accessible.EditableText
                    Accessible.name: qsTr("Filter notes")
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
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
                        C.Button { objectName: "notesRetryButton"; text: qsTr("Try again"); onClicked: engine.refresh() }
                    }
                    EmptyState {
                        anchors.centerIn: parent
                        visible: engine.state === "ready" && engine.filtered(root.filterText).length === 0
                        glyph: "pencil"
                        title: root.filterText.length > 0 ? qsTr("No notes match") : qsTr("No notes yet")
                        detail: root.filterText.length > 0 ? qsTr("Try a different filter.") : qsTr("Create a note to capture ideas for this project.")
                    }
                    ListView {
                        anchors.fill: parent
                        clip: true
                        visible: engine.state === "ready" && engine.filtered(root.filterText).length > 0
                        model: engine.filtered(root.filterText)
                        boundsBehavior: Flickable.StopAtBounds
                        delegate: C.ItemDelegate {
                            id: phoneRow
                            required property var modelData
                            width: ListView.view.width
                            objectName: "noteRow-" + modelData.id
                            padding: Look.space3
                            Accessible.role: Accessible.ListItem
                            Accessible.name: modelData.title !== "" ? modelData.title : qsTr("Untitled note")
                            onClicked: root.openNote(modelData.id)
                            background: Rectangle {
                                color: phoneRow.hovered ? Look.hover : "transparent"
                                Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: Look.hairline }
                            }
                            contentItem: ColumnLayout {
                                spacing: 2
                                TaosText { Layout.fillWidth: true; text: modelData.title !== "" ? modelData.title : qsTr("Untitled note"); font.pixelSize: Look.body; font.weight: Font.DemiBold; color: Look.text; elide: Text.ElideRight }
                                TaosText { Layout.fillWidth: true; text: modelData.preview !== "" ? modelData.preview : qsTr("No content"); font.pixelSize: Look.small; color: Look.textSecondary; elide: Text.ElideRight }
                                TaosText { Layout.fillWidth: true; text: (modelData.authorId || qsTr("Unknown author")) + " · " + Qt.formatDateTime(new Date(modelData.updatedAt * 1000), "yyyy-MM-dd hh:mm"); font.pixelSize: Look.small; color: Look.textTertiary; elide: Text.ElideRight }
                            }
                        }
                    }
                }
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
                    C.Button {
                        objectName: "deleteNoteButton"
                        visible: !root.composing && engine.currentNoteId !== "" && !root.confirmDelete
                        text: qsTr("Delete")
                        onClicked: root.confirmDelete = true
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("Delete note")
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: Look.space3
                    visible: root.composing
                    TaosText { text: qsTr("New note"); font.pixelSize: Look.title; font.weight: Font.DemiBold; color: Look.text }
                    C.TextField {
                        objectName: "noteTitleField"
                        Layout.fillWidth: true
                        placeholderText: qsTr("Title")
                        text: titleField.text
                        onTextChanged: titleField.text = text
                        color: Look.text
                        placeholderTextColor: Look.textTertiary
                        background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: 1; border.color: Look.hairline }
                        Accessible.role: Accessible.EditableText
                        Accessible.name: qsTr("Note title")
                    }
                    C.ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        C.TextArea {
                            objectName: "noteBodyField"
                            placeholderText: qsTr("Write the note in plain text. Markdown is supported when reading.")
                            text: bodyField.text
                            onTextChanged: bodyField.text = text
                            wrapMode: TextEdit.Wrap
                            color: Look.text
                            placeholderTextColor: Look.textTertiary
                            background: Rectangle { radius: Look.radiusControl; color: Look.field; border.width: 1; border.color: Look.hairline }
                            Accessible.role: Accessible.EditableText
                            Accessible.name: qsTr("Note body")
                        }
                    }
                    TaosText { visible: engine.actionError !== ""; text: engine.actionError; color: Look.danger; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    C.Button {
                        objectName: "saveNoteButton"
                        Layout.alignment: Qt.AlignRight
                        text: engine.busy ? qsTr("Saving...") : qsTr("Save note")
                        enabled: !engine.busy
                        onClicked: { engine.createNote(root.draftTitle, root.draftBody); root.composing = false }
                        Accessible.role: Accessible.Button
                        Accessible.name: text
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: Look.space3
                    visible: !root.composing && engine.currentNoteId !== ""
                    TaosText { Layout.fillWidth: true; text: engine.currentNote.title !== undefined && engine.currentNote.title !== "" ? engine.currentNote.title : qsTr("Untitled note"); font.pixelSize: Look.title; font.weight: Font.DemiBold; color: Look.text; wrapMode: Text.Wrap }
                    TaosText { text: (engine.currentNote.authorId || qsTr("Unknown author")) + " · " + Qt.formatDateTime(new Date((engine.currentNote.updatedAt || 0) * 1000), "yyyy-MM-dd hh:mm"); font.pixelSize: Look.small; color: Look.textTertiary }
                    Rectangle {
                        Layout.fillWidth: true
                        visible: root.confirmDelete
                        radius: Look.radiusControl
                        color: Look.tint(Look.danger, 0.10)
                        border.width: 1
                        border.color: Look.tint(Look.danger, 0.35)
                        implicitHeight: confirmPhone.implicitHeight + Look.space4
                        ColumnLayout {
                            id: confirmPhone
                            anchors.fill: parent
                            anchors.margins: Look.space3
                            spacing: Look.space2
                            TaosText { Layout.fillWidth: true; text: qsTr("Delete this note? This cannot be undone."); color: Look.text; wrapMode: Text.Wrap }
                            RowLayout {
                                Layout.alignment: Qt.AlignRight
                                spacing: Look.space2
                                C.Button { objectName: "cancelDeleteNoteButton"; text: qsTr("Keep note"); onClicked: root.confirmDelete = false }
                                C.Button { objectName: "confirmDeleteNoteButton"; text: qsTr("Delete note"); onClicked: root.doDelete() }
                            }
                        }
                    }
                    TaosText { visible: engine.actionError !== ""; text: engine.actionError; color: Look.danger; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }
                    C.ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        C.TextArea {
                            objectName: "noteBodyView"
                            readOnly: true
                            textFormat: TextEdit.RichText
                            text: engine.currentNoteHtml
                            wrapMode: TextEdit.Wrap
                            color: Look.text
                            selectionColor: Look.selection
                            background: Rectangle { color: "transparent" }
                            Accessible.role: Accessible.StaticText
                            Accessible.name: qsTr("Note content")
                            onLinkActivated: (link) => Qt.openUrlExternally(link)
                        }
                    }
                }
            }
        }
    }
}
