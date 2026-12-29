// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A round mark with a glyph, or a number, on a full colour.
Rectangle {
    id: root
    property string glyph: ""
    property string number: ""
    property string hue: "blue"
    implicitWidth: Look.discRow
    implicitHeight: Look.discRow
    radius: width / 2
    color: Look.fillHue(hue)
    Accessible.ignored: true
    Glyph { anchors.centerIn: parent; visible: root.number === ""; name: root.glyph; size: parent.width * 0.5
            stroke: 2; color: Look.avatarInk }
    TaosText { anchors.centerIn: parent; visible: root.number !== ""; text: root.number; font.weight: Font.Bold
               color: Look.avatarInk }
}
