// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A label beside a name: a small dot and the word, both in the label's colour. The word says it, the colour
// only helps. `tone` is one of Look.hue()'s names.
Row {
    id: root
    property string text: ""
    property string tone: "grey"
    spacing: 5
    Accessible.ignored: true
    Rectangle { width: 7; height: 7; radius: 3.5; color: Look.hue(root.tone); anchors.verticalCenter: parent.verticalCenter }
    TaosText { text: root.text; font.pixelSize: Look.caption; font.weight: Font.DemiBold; color: Look.hue(root.tone) }
}
