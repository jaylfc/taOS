// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Read view for a note. Shows title, meta, and markdown-rendered body.
ColumnLayout {
    id: root
    property var note: ({})
    property string noteHtml: ""
    property bool confirmDelete: false
    signal requestDelete()
    signal confirmDeleteNow()
    signal cancelDelete()

    spacing: Look.space3

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        TaosText {
            Layout.fillWidth: true
            text: root.note.title !== undefined && root.note.title !== "" ? root.note.title : qsTr("Untitled note")
            font.pixelSize: Look.title
            font.weight: Font.DemiBold
            color: Look.text
            wrapMode: Text.Wrap
        }
        C.Button {
            objectName: "deleteNoteButton"
            visible: !root.confirmDelete
            text: qsTr("Delete")
            onClicked: root.requestDelete()
            Accessible.role: Accessible.Button
            Accessible.name: qsTr("Delete note")
        }
    }

    TaosText {
        text: ((root.note.authorId || qsTr("Unknown author")) + " · " + Qt.formatDateTime(new Date((root.note.updatedAt || 0) * 1000), "yyyy-MM-dd hh:mm"))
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
                    onClicked: root.cancelDelete()
                    Accessible.role: Accessible.Button
                    Accessible.name: text
                }
                C.Button {
                    objectName: "confirmDeleteNoteButton"
                    text: qsTr("Delete note")
                    onClicked: root.confirmDeleteNow()
                    Accessible.role: Accessible.Button
                    Accessible.name: text
                }
            }
        }
    }

    Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

    C.ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        C.TextArea {
            objectName: "noteBodyView"
            readOnly: true
            textFormat: TextEdit.RichText
            text: root.noteHtml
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
