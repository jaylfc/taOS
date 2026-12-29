// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// A round or pill-shaped control of the music and timer card. `name` is what a screen reader and an agent press.
Rectangle {
    id: key
    property string name: ""
    property string label: ""
    property string glyph: ""
    property bool filledGlyph: false
    property bool primary: false
    property bool solid: false      // the light round play/pause button of the picture
    property bool bare: false       // no background until hovered
    property bool focusedByKeys: false
    property int glyphSize: 16
    signal activated()

    readonly property color fg: primary ? Theme.accentText : (solid ? Theme.ground : Theme.text)
    implicitHeight: 34
    implicitWidth: label !== "" ? keyRow.implicitWidth + 30 : implicitHeight
    radius: height / 2
    color: primary ? Theme.accent
         : solid ? Theme.text
         : area.containsMouse ? Theme.hover
         : bare ? "transparent"
         : Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, Theme.variant === "light" ? 0.10 : 0.14)
    opacity: area.pressed ? 0.75 : 1
    border.width: focusedByKeys ? 2 : 0
    border.color: Theme.focusRing
    Accessible.role: Accessible.Button
    Accessible.name: name !== "" ? name : label
    Accessible.focusable: true
    Accessible.focused: focusedByKeys
    Accessible.onPressAction: key.activated()

    Row {
        id: keyRow
        anchors.centerIn: parent
        spacing: 7
        PillGlyph {
            visible: key.glyph !== ""
            anchors.verticalCenter: parent.verticalCenter
            width: key.glyphSize; height: key.glyphSize
            svgPath: key.glyph
            filled: key.filledGlyph
            color: key.fg
        }
        Text {
            visible: key.label !== ""
            anchors.verticalCenter: parent.verticalCenter
            text: key.label
            textFormat: Text.PlainText
            font.family: Theme.fontStack
            font.pixelSize: Math.max(Dock.minText, 11, Math.round(Theme.fontSize * 14 / 13))
            font.weight: Font.DemiBold
            color: key.fg
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: key.activated()
    }
}
