// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Note list: shows title, first line, author and time; emits selected(noteId).
ListView {
    id: root
    property string selectedId: ""
    property bool narrow: false
    signal selected(string noteId)

    function previewText(s) {
        let t = (s || "").replace(/^#{1,6}\s+/, "")
        t = t.replace(/^[\-*+]\s+/, "")
        t = t.replace(/^\d+\.\s+/, "")
        t = t.replace(/[*_`~]/g, "")
        t = t.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
        return t.trim()
    }

    clip: true
    spacing: 0
    boundsBehavior: Flickable.StopAtBounds
    C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }

    delegate: C.ItemDelegate {
        id: row
        required property var modelData
        width: ListView.view.width
        objectName: "noteRow-" + modelData.id
        padding: Look.space3
        implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                                 implicitContentHeight + topPadding + bottomPadding,
                                 root.narrow ? Look.minHit : 0)
        hoverEnabled: true
        highlighted: root.selectedId === modelData.id
        Accessible.role: Accessible.ListItem
        Accessible.name: modelData.title !== "" ? modelData.title : qsTr("Untitled note")
        onClicked: root.selected(modelData.id)
        background: Rectangle {
            color: row.highlighted ? Look.selection : (row.hovered ? Look.hover : "transparent")
            Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: Look.hairline }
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
                text: root.previewText(modelData.preview) !== "" ? root.previewText(modelData.preview) : qsTr("No content")
                font.pixelSize: Look.small
                color: Look.textSecondary
                elide: Text.ElideRight
            }
            TaosText {
                Layout.fillWidth: true
                text: (modelData.authorName || qsTr("Unknown")) + " · " + Qt.formatDateTime(new Date(modelData.updatedAt * 1000), "d MMM yyyy, hh:mm")
                font.pixelSize: Look.small
                color: Look.textTertiary
                elide: Text.ElideRight
            }
        }
    }
}
