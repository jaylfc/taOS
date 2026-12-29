// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The square beside a provider's name: its logo, else its letters or a glyph on its colour.
Item {
    id: root
    property var mark: ({})
    property real size: 34
    readonly property string logo: mark.logo || ""
    implicitWidth: size
    implicitHeight: size
    Accessible.ignored: true

    Rectangle { // artwork stands on white in every theme, as the makers draw it
        anchors.fill: parent
        visible: root.logo !== ""
        radius: root.size * 0.25
        color: Look.avatarInk
        border.width: 1
        border.color: Look.hairline
        Image {
            anchors.centerIn: parent
            width: Math.round(root.size * 0.7)
            height: width
            source: root.logo !== "" ? Qt.resolvedUrl("icons/" + root.logo + ".png") : ""
            sourceSize: Qt.size(width * 2, height * 2)
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
        }
    }
    Rectangle {
        anchors.fill: parent
        visible: root.logo === ""
        radius: root.size * 0.25
        color: Look.fillHue(root.mark.hue || "grey")
        TaosText {
            anchors.centerIn: parent
            visible: text !== ""
            text: root.mark.letter || ""
            color: Look.avatarInk
            font.pixelSize: Math.round(root.size * (text.length > 1 ? 0.38 : 0.44))
            font.weight: Font.Bold
        }
        Glyph {
            anchors.centerIn: parent
            visible: (root.mark.letter || "") === ""
            name: root.mark.glyph || "plug"
            size: Math.round(root.size * 0.56)
            color: Look.avatarInk
        }
    }
}
