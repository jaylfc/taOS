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
    text: face.hasPill ? Pill.restText : ""
    textFormat: Text.PlainText
    elide: Text.ElideRight
    horizontalAlignment: Text.AlignHCenter
    font.family: Theme.fontStack
    font.pixelSize: face.labelPx
    font.weight: Font.Normal
    readonly property bool goesToDecisions: face.hasPill && Pill.decisionsWaiting
    color: goesToDecisions ? face.ink : face.mutedInk
    Accessible.role: face.locked ? Accessible.StaticText : Accessible.Button
    Accessible.name: text
    Accessible.description: face.locked ? "" : face.nothingWaits ? qsTr("Opens Notifications") : qsTr("Opens Decisions")
    Accessible.onPressAction: if (!face.locked) face.openRest()
    MouseArea {  // press: Notifications when nothing waits, else Decisions
        anchors.fill: parent
        enabled: !face.locked && !face.vertical
        cursorShape: Qt.PointingHandCursor
        onClicked: face.openRest()
    }
}
