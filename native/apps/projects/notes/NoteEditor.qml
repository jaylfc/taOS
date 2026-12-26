// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Editor for a note. Plain text, with an unsaved mark and a save action.
// The draft lives in the engine/draft state owned by NotesTab; this view only shows it.
ColumnLayout {
    id: root
    required property var engine
    required property bool narrow
    required property bool saving
    required property string draftTitle
    required property string draftBody
    required property bool dirty
    required property bool editingExisting
    property string conflictTitle: ""
    property string conflictBody: ""
    property double conflictUpdatedAt: 0
    property bool hasConflict: false

    signal titleEdited(string text)
    signal bodyEdited(string text)
    signal saveRequested()
    signal cancelRequested()
    signal keepMineRequested()
    signal showTheirsRequested()

    spacing: Look.space3

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        TaosText {
            Layout.fillWidth: true
            text: root.editingExisting ? qsTr("Edit note") : qsTr("New note")
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            color: Look.text
        }
        TaosText {
            objectName: "noteUnsavedMark"
            visible: root.dirty && !root.saving
            text: qsTr("Unsaved changes")
            color: Look.textSecondary
            font.pixelSize: Look.small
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
        text: root.draftTitle
        onTextChanged: root.titleEdited(text)
        Keys.onPressed: (event) => {
            if ((event.modifiers & Qt.ControlModifier) && event.key === Qt.Key_S) {
                root.saveRequested()
                event.accepted = true
            }
        }
    }

    C.ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.TextArea {
            id: bodyField
            objectName: "noteBodyField"
            placeholderText: qsTr("Write the note in plain text.")
            text: root.draftBody
            onTextChanged: root.bodyEdited(text)
            readOnly: root.saving
            wrapMode: TextEdit.Wrap
            color: Look.text
            placeholderTextColor: Look.textTertiary
            background: Rectangle {
                radius: Look.radiusControl
                color: Look.field
                border.width: parent.activeFocus ? 2 : 1
                border.color: parent.activeFocus ? Look.focusRing : Look.hairline
            }
            Accessible.role: Accessible.EditableText
            Accessible.name: qsTr("Note body")
            Keys.onPressed: (event) => {
                if ((event.modifiers & Qt.ControlModifier) && event.key === Qt.Key_S) {
                    root.saveRequested()
                    event.accepted = true
                }
            }
        }
    }

    Rectangle {
        objectName: "noteConflictBox"
        Layout.fillWidth: true
        visible: root.hasConflict
        radius: Look.radiusControl
        color: Look.tint(Look.warning, 0.12)
        border.width: 1
        border.color: Look.tint(Look.warning, 0.35)
        implicitHeight: conflictCol.implicitHeight + Look.space4
        ColumnLayout {
            id: conflictCol
            anchors.fill: parent
            anchors.margins: Look.space3
            spacing: Look.space2
            TaosText {
                objectName: "noteConflictTitle"
                Layout.fillWidth: true
                text: qsTr("This note changed somewhere else while you were editing.")
                color: Look.text
                wrapMode: Text.Wrap
                font.pixelSize: Look.body
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                text: qsTr("Your text is still here. You can keep your version, or see the version from the controller.")
                color: Look.textSecondary
                wrapMode: Text.Wrap
                font.pixelSize: Look.small
            }
            TaosText {
                objectName: "noteConflictTheirs"
                Layout.fillWidth: true
                visible: root.conflictTitle !== "" || root.conflictBody !== ""
                text: qsTr("Their version: %1").arg(root.conflictTitle !== "" ? root.conflictTitle : qsTr("Untitled note"))
                color: Look.textSecondary
                wrapMode: Text.Wrap
                font.pixelSize: Look.small
                elide: Text.ElideRight
                maximumLineCount: 2
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: Look.space2
                TaosButton {
                    objectName: "noteConflictShowTheirs"
                    text: qsTr("Show theirs")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: root.showTheirsRequested()
                }
                TaosButton {
                    objectName: "noteConflictKeepMine"
                    variant: "primary"
                    text: qsTr("Keep mine")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: root.keepMineRequested()
                }
            }
        }
    }

    TaosText {
        objectName: "noteFormError"
        visible: root.engine.actionError !== "" && !root.engine.deleting
        text: root.engine.actionError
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
            enabled: !root.saving
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            onClicked: root.cancelRequested()
        }
        TaosButton {
            objectName: "saveNoteButton"
            variant: "primary"
            text: root.saving ? qsTr("Saving...") : qsTr("Save note")
            enabled: !root.saving
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            onClicked: root.saveRequested()
        }
    }
}
