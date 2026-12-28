// SPDX-License-Identifier: AGPL-3.0-or-later
// A loaded model or a running job: disc, name, one line, a figure at the right.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

Item {
    id: row
    property string glyph: "cpu"
    property string hue: "purple"
    property string name: ""
    property string line: ""
    property string figure: ""
    implicitHeight: Math.max(58, words.implicitHeight + Look.space3)
    Layout.fillWidth: true
    Accessible.role: Accessible.ListItem
    Accessible.name: name
    Accessible.description: [line, figure].filter(function (s) { return s !== "" }).join(", ")
    Rectangle { visible: row.y > 30; width: parent.width; height: 1; color: Look.hairline }
    RowLayout {
        anchors.fill: parent
        spacing: Look.space3 + Look.space1 / 2
        Avatar { filled: true; glyph: row.glyph; agentColor: Look.fillHue(row.hue); size: Look.discRow }
        Column {
            id: words
            Layout.fillWidth: true
            TaosText { width: parent.width; text: row.name; font.weight: Font.DemiBold; elide: Text.ElideRight }
            TaosText { width: parent.width; visible: text !== ""; text: row.line; elide: Text.ElideRight
                       font.pixelSize: Look.line; color: Look.textSecondary }
        }
        TaosText { visible: text !== ""; text: row.figure; tabular: true; font.pixelSize: Look.line; color: Look.textSecondary }
    }
}
