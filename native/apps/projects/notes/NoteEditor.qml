// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The form for a note: title and plain text. The text itself lives in the engine's draft; this only shows and edits it.
ColumnLayout {
    id: root
    required property var engine
    required property bool narrow
    required property real room     ///< the height of the page
    readonly property bool saving: engine.busy && !engine.deleting
    readonly property bool failed: engine.actionError !== "" && !engine.deleting

    spacing: Look.space3
    Keys.onEscapePressed: engine.leave()

    // a new note starts at its title, an existing one at its text
    function focusStart() {
        if (visible && engine.draftOpen && engine.asking === "")
            (engine.draftIsEdit ? bodyField : titleField).forceActiveFocus()
    }
    onVisibleChanged: if (visible) Qt.callLater(focusStart)
    Connections {
        target: root.engine
        function onActionErrorChanged() {
            if (root.visible && root.failed)
                bodyField.Accessible.announce(root.engine.actionError, Accessible.Assertive)
        }
        function onConflictChanged() {
            if (root.visible && root.engine.hasConflict)
                bodyField.Accessible.announce(conflictTitle.text, Accessible.Assertive)
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        TaosText {
            Layout.fillWidth: true
            text: root.engine.draftIsEdit ? qsTr("Edit note") : qsTr("New note")
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            color: Look.text
        }
        TaosText {
            objectName: "noteUnsavedMark"
            visible: root.engine.draftDirty && !root.saving
            text: qsTr("Unsaved changes")
            color: Look.textSecondary
            font.pixelSize: Look.small
            Accessible.ignored: false    // TaosText leaves itself out unless told
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }

    TaosField {
        id: titleField
        objectName: "noteTitleField"
        Layout.fillWidth: true
        Layout.minimumHeight: root.narrow ? Look.minHit : 0
        placeholderText: qsTr("Title")
        accessibleName: qsTr("Note title")
        readOnly: root.saving
        text: root.engine.draftTitle
        onTextChanged: root.engine.draftTitle = text
    }

    C.ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 88
        Layout.preferredHeight: 88
        C.ScrollBar.vertical.interactive: !Look.phoneRoom(Window.width)
        C.TextArea {
            id: bodyField
            objectName: "noteBodyField"
            placeholderText: qsTr("Write the note in plain text.")
            textFormat: TextEdit.PlainText
            text: root.engine.draftBody
            onTextChanged: root.engine.draftBody = text
            readOnly: root.saving
            font.family: Look.family
            font.pixelSize: Look.body
            wrapMode: TextEdit.Wrap
            color: Look.text
            selectionColor: Look.selection
            selectedTextColor: Look.text
            placeholderTextColor: Look.textTertiary
            background: Rectangle {
                radius: Look.radiusControl
                color: Look.field
                border.width: bodyField.activeFocus ? 2 : 1
                border.color: bodyField.activeFocus ? Look.focusRing : Look.hairline
            }
            Accessible.role: Accessible.EditableText
            Accessible.name: qsTr("Note body")
        }
    }

    Rectangle {
        objectName: "noteConflictBox"
        Layout.fillWidth: true
        visible: root.engine.hasConflict
        radius: Look.radiusControl
        color: Look.tint(Look.warning, 0.12)
        border.width: 1
        border.color: Look.tint(Look.warning, 0.35)
        implicitHeight: conflictCol.implicitHeight + 2 * Look.space3
        ColumnLayout {
            id: conflictCol
            anchors.fill: parent
            anchors.margins: Look.space3
            spacing: Look.space2
            TaosText {
                id: conflictTitle
                objectName: "noteConflictTitle"
                Layout.fillWidth: true
                text: qsTr("This note was changed somewhere else while you were writing.")
                wrapMode: Text.Wrap
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                text: qsTr("Your text is above and theirs is below. Nothing is saved until you choose.")
                color: Look.textSecondary
                wrapMode: Text.Wrap
                font.pixelSize: Look.small
            }
            TaosText {
                objectName: "noteConflictTheirTitle"
                Layout.fillWidth: true
                text: root.engine.conflictNote.title || qsTr("Untitled note")
                textFormat: Text.PlainText
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
            }
            C.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(56, Math.min(theirs.implicitHeight, root.room * 0.6 - 170))
                C.ScrollBar.vertical.interactive: !Look.phoneRoom(Window.width)
                C.TextArea {
                    id: theirs
                    objectName: "noteConflictTheirs"
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    text: root.engine.conflictNote.body || ""
                    placeholderText: qsTr("No content")
                    placeholderTextColor: Look.textTertiary
                    font.family: Look.family
                    font.pixelSize: Look.body
                    wrapMode: TextEdit.Wrap
                    color: Look.text
                    selectionColor: Look.selection
                    selectedTextColor: Look.text
                    background: Rectangle {
                        radius: Look.radiusControl
                        color: Look.field
                        border.width: theirs.activeFocus ? 2 : 1
                        border.color: theirs.activeFocus ? Look.focusRing : Look.hairline
                    }
                    Accessible.role: Accessible.StaticText
                    Accessible.name: qsTr("Their version")
                    Accessible.description: text
                }
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: Look.space2
                TaosButton {
                    objectName: "noteConflictUseTheirs"
                    text: qsTr("Use theirs")
                    Accessible.description: qsTr("Throws away what you wrote")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: root.engine.useTheirs()
                }
                TaosButton {
                    objectName: "noteConflictKeepMine"
                    variant: "primary"
                    text: qsTr("Keep mine")
                    Accessible.description: qsTr("Saves your text over theirs")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: root.engine.keepMine()
                }
            }
        }
    }

    TaosText {
        objectName: "noteFormError"
        visible: root.failed
        text: root.engine.actionError
        color: Look.danger
        font.pixelSize: Look.small
        wrapMode: Text.Wrap
        Layout.fillWidth: true
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }

    RowLayout {
        visible: !root.engine.hasConflict   // the box above has the two answers
        Layout.alignment: Qt.AlignRight
        spacing: Look.space2
        TaosButton {
            objectName: "cancelNoteButton"
            text: qsTr("Cancel")
            enabled: !root.saving
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            onClicked: root.engine.leave()
        }
        TaosButton {
            objectName: "saveNoteButton"
            variant: "primary"
            text: root.saving ? qsTr("Saving...") : root.failed ? qsTr("Try again") : qsTr("Save note")
            enabled: !root.saving
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            onClicked: root.engine.saveDraft()
        }
    }
}
