// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The resting pill: what the dock says when nothing else is shown.
Text {
    required property Item face
    objectName: "pillRestLabel"
    visible: !face.cardShown && (face.kind === "rest" || (face.locked && face.kind !== "volume" && face.kind !== "media"))
    anchors.centerIn: parent
    width: Math.min(implicitWidth, parent.width)
    text: qsTr("Nothing needs you")
    textFormat: Text.PlainText
    elide: Text.ElideRight
    horizontalAlignment: Text.AlignHCenter
    font.family: Theme.fontStack
    font.pixelSize: face.labelPx
    font.weight: Font.Normal
    color: face.mutedInk
    Accessible.role: face.locked ? Accessible.StaticText : Accessible.Button
    Accessible.name: text
    Accessible.description: face.locked ? "" : qsTr("Opens the timer")
    Accessible.onPressAction: if (!face.locked) face.openCard()
    MouseArea {  // press the resting pill to start a timer
        anchors.fill: parent
        enabled: !face.locked && !face.vertical
        cursorShape: Qt.PointingHandCursor
        onClicked: face.openCard()
    }
}
