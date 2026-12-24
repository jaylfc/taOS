// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One file or folder: its picture, name, size and when it changed.
C.ItemDelegate {
    id: root
    required property string name
    required property bool isDir
    required property string sizeText
    required property string dateText
    required property string glyph
    property bool selected: false
    property bool focusShown: false
    property bool narrow: false
    property int edge: Look.space5
    property int sizeColumn: 96
    property int dateColumn: 140
    objectName: "fileRow-" + name
    implicitHeight: narrow ? 52 : 40
    leftPadding: edge; rightPadding: edge; topPadding: 0; bottomPadding: 0
    hoverEnabled: true
    focusPolicy: Qt.NoFocus   // the list has the focus; arrows move the selection
    Accessible.role: Accessible.ListItem
    Accessible.name: isDir ? qsTr("%1, folder, changed %2").arg(name).arg(dateText)
                           : qsTr("%1, file, %2, changed %3").arg(name).arg(sizeText).arg(dateText)
    Accessible.selected: selected
    Accessible.onPressAction: clicked()
    background: Item {
        Rectangle {
            anchors { fill: parent; leftMargin: root.edge - Look.space2; rightMargin: root.edge - Look.space2 }
            radius: Look.radiusControl
            color: root.selected ? Look.selection : root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
            border.width: root.focusShown ? 2 : 0
            border.color: Look.focusRing
        }
    }
    contentItem: RowLayout {
        spacing: Look.space3
        Glyph { name: root.glyph; size: 20; stroke: 1.6; color: root.isDir ? Look.accent : Look.textSecondary }
        TaosText { text: root.name; Layout.fillWidth: true; elide: Text.ElideMiddle
                   font.pixelSize: Look.body; font.weight: root.isDir ? Font.DemiBold : Font.Normal }
        TaosText { text: root.sizeText; Layout.preferredWidth: root.narrow ? 72 : root.sizeColumn; tabular: true
                   horizontalAlignment: Text.AlignRight; color: Look.textSecondary; font.pixelSize: Look.small }
        TaosText { text: root.dateText; Layout.preferredWidth: root.narrow ? 96 : root.dateColumn; tabular: true
                   horizontalAlignment: Text.AlignRight; color: Look.textSecondary; font.pixelSize: Look.small
                   elide: Text.ElideRight }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
