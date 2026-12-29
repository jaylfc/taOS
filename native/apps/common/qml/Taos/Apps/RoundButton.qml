// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import Taos.Style 1.0

// A round button with an icon only: 36 px, 44 on a phone. It has no words, so `accessibleName` is required:
// without it a screen reader hears nothing, and it warns. The name is also shown on hover.
C.AbstractButton {
    id: root
    property string glyph: ""
    property string accessibleName: ""
    property bool primary: false
    property real size: Look.phoneRoom(Window.width) ? Look.minHit : 36

    implicitWidth: size
    implicitHeight: size
    TouchTarget {}
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    scale: down ? 0.95 : 1
    Behavior on scale { NumberAnimation { duration: Look.fast; easing.type: Look.ease } }
    Component.onCompleted: if (accessibleName === "")
        console.warn("RoundButton: no accessibleName for the button with glyph \"" + glyph + "\"")

    background: Rectangle {
        radius: height / 2
        color: !root.enabled ? Look.disabledFill
             : root.primary ? (root.down ? Look.tint(Look.accent, 0.78) : root.hovered ? Look.tint(Look.accent, 0.90) : Look.accent)
             : root.down ? Qt.tint(Look.control, Look.pressed) : root.hovered ? Qt.tint(Look.control, Look.hover) : Look.control
        Behavior on color { ColorAnimation { duration: Look.fast } }
        Rectangle {
            anchors.fill: parent; anchors.margins: -3; radius: height / 2
            color: "transparent"; border.width: 2; border.color: Look.focusRing
            visible: root.visualFocus
        }
    }
    contentItem: Glyph {
        objectName: "roundGlyph"
        name: root.glyph
        size: 16
        stroke: root.glyph === "more" ? 3 : 2
        color: !root.enabled ? Look.disabledText : root.primary ? Look.accentText : Look.text
    }
    // the name on hover, in the theme's colours, as the title bar's buttons show theirs
    C.ToolTip {
        id: tip
        objectName: "roundTip"
        visible: root.hovered && root.accessibleName !== ""
        delay: 600
        text: root.accessibleName
        y: root.height + 4
        padding: 5
        leftPadding: 8
        rightPadding: 8
        contentItem: TaosText { text: tip.text; font.pixelSize: Look.small }
        background: Rectangle { radius: 6; color: Look.raised; border.width: 1; border.color: Look.hairline }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
