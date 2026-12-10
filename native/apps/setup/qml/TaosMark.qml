// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Style 1.0

// The taOS brand badge, drawn (no bitmap asset): a dark rounded plate with a
// hairline chrome edge and the "taOS" wordmark. Matches the monochrome brand
// (black plate, silver lettering) in the dark native theme. Used on the
// welcome step (msg 10125 item 2).
Item {
    id: mark
    property int size: 96

    implicitWidth: mark.size
    implicitHeight: Math.round(mark.size * 0.72)
    width: implicitWidth
    height: implicitHeight

    // Plate: dark body, chrome border, slight vertical sheen.
    Rectangle {
        anchors.fill: parent
        radius: Math.round(mark.size * 0.2)
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.lighter(TaosStyle.ground, 1.5) }
            GradientStop { position: 0.5; color: Qt.lighter(TaosStyle.ground, 1.15) }
            GradientStop { position: 1.0; color: Qt.lighter(TaosStyle.ground, 1.35) }
        }
        border.width: 1
        border.color: Qt.rgba(TaosStyle.text.r, TaosStyle.text.g, TaosStyle.text.b, 0.35)
        Rectangle {
            anchors { fill: parent; margins: Math.max(1, Math.round(mark.size * 0.03)) }
            radius: Math.round(mark.size * 0.2) - Math.max(1, Math.round(mark.size * 0.03))
            color: Qt.darker(TaosStyle.ground, 1.4)
        }
    }

    // Wordmark: lowercase "taos" in the brand's rounded sans, silver on black.
    Txt {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -Math.round(mark.size * 0.06)
        text: "taos"
        font.pixelSize: Math.round(mark.size * 0.34)
        font.weight: Font.Bold
        font.letterSpacing: -mark.size * 0.01
        color: TaosStyle.text
    }

    // Chrome divider bar under the wordmark, as on the badge.
    Rectangle {
        anchors {
            left: parent.left; right: parent.right
            bottom: parent.bottom
            bottomMargin: Math.round(mark.size * 0.14)
            leftMargin: Math.round(mark.size * 0.16)
            rightMargin: Math.round(mark.size * 0.16)
        }
        height: Math.max(2, Math.round(mark.size * 0.045))
        radius: height / 2
        color: Qt.rgba(TaosStyle.text.r, TaosStyle.text.g, TaosStyle.text.b, 0.75)
    }
}
