// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// A row of a CardGroup: glyph, a name, one line under it, and what is put inside it on the right.
ColumnLayout {
    id: root
    default property alias trailing: end.data
    property string glyph: ""
    property string title: ""
    property string detail: ""
    property bool first: false
    Layout.fillWidth: true
    spacing: 0

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; visible: !root.first; color: Look.hairline }
    RowLayout {
        Layout.fillWidth: true
        Layout.minimumHeight: 56
        spacing: Look.space3
        Glyph { visible: root.glyph !== ""; name: root.glyph; size: 20; color: Look.textSecondary }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.topMargin: 9
            Layout.bottomMargin: 9
            spacing: 0
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: root.title + (root.detail !== "" ? ": " + root.detail : "")
            TaosText {
                Layout.fillWidth: true
                text: root.title
                wrapMode: Text.Wrap
                font.weight: Font.DemiBold
            }
            TaosText {
                Layout.fillWidth: true
                visible: text !== ""
                text: root.detail
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                font.pixelSize: Look.line
                color: Look.textSecondary
            }
        }
        RowLayout { id: end; spacing: Look.space2 }
    }
}
