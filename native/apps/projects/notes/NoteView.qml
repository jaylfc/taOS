// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Read view for a note. Shows title, author and time, and the markdown-rendered body.
ColumnLayout {
    id: root
    property var note: ({})
    property string noteHtml: ""
    property var engine: null
    property bool narrow: false
    property bool busy: false
    property bool confirmDelete: false
    signal requestEdit()
    signal requestDelete()
    signal confirmDeleteNow()
    signal cancelDelete()
    function focusStart() { if (visible) editButton.forceActiveFocus() }

    spacing: Look.space3

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        TaosText {
            Layout.fillWidth: true
            text: root.note.title !== undefined && root.note.title !== "" ? root.note.title : qsTr("Untitled note")
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            color: Look.text
            wrapMode: Text.Wrap
        }
        TaosButton {
            id: editButton
            objectName: "editNoteButton"
            visible: !root.confirmDelete
            enabled: !root.busy
            text: qsTr("Edit")
            glyph: "pencil"
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            onClicked: root.requestEdit()
        }
        TaosButton {
            objectName: "deleteNoteButton"
            visible: !root.confirmDelete
            enabled: !root.busy
            text: qsTr("Delete")
            glyph: "trash"
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            onClicked: root.requestDelete()
        }
    }

    TaosText {
        text: ((root.note.authorName || qsTr("Unknown")) + " · " + Qt.formatDateTime(new Date((root.note.updatedAt || 0) * 1000), "d MMM yyyy, hh:mm"))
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
            TaosText {
                objectName: "noteDeleteError"
                Layout.fillWidth: true
                visible: root.engine !== null && root.engine.actionError !== ""
                text: root.engine !== null ? root.engine.actionError : ""
                color: Look.danger
                wrapMode: Text.Wrap
                font.pixelSize: Look.small
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: Look.space2
                TaosButton {
                    objectName: "cancelDeleteNoteButton"
                    enabled: !root.busy
                    text: qsTr("Keep note")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: root.cancelDelete()
                }
                TaosButton {
                    objectName: "confirmDeleteNoteButton"
                    variant: "danger"
                    enabled: !root.busy
                    text: root.busy ? qsTr("Deleting...") : qsTr("Delete note")
                    Layout.minimumHeight: root.narrow ? Look.minHit : 0
                    onClicked: root.confirmDeleteNow()
                }
            }
        }
    }

    Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

    C.ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.TextArea {
            id: bodyView
            objectName: "noteBodyView"
            readOnly: true
            textFormat: TextEdit.RichText
            text: bodyView.linkedHtml
            // TextArea draws links in Qt's own dark blue; a web link takes the accent colour instead
            readonly property string linkedHtml: root.noteHtml.replace(/<a\s+href="/g, '<a style="color:' + Look.accent + '" href="')
            font.family: Look.family
            font.pixelSize: Look.body
            wrapMode: TextEdit.Wrap
            color: Look.text
            selectionColor: Look.selection
            background: Rectangle { color: "transparent" }
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Note content")
            // only http and https open, and the engine decides that
            onLinkActivated: (link) => { if (root.engine !== null) root.engine.openLink(link) }
        }
    }
}
